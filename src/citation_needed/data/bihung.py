"""Reproducible, idempotent cleaning pipeline for the bihungorg/bihung lexicon.

License note:
- This pipeline code is MIT licensed.
- Output lexicon data derived from `bihungorg/bihung` (`data.json`,
  `data-roman.json`, sourced from Bodo Sahitya Sabha publications) remains
  **CC BY-SA 4.0**. Always attribute `bihung.org` and Bodo Sahitya Sabha.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from citation_needed.normalize.bodo import BODO_APOSTROPHE, bodo_letter_slug, normalize_bodo
from citation_needed.normalize.common import clean_unicode

# Raw source labels (note upstream typo `fundamental adminstrative`!)
SOURCE_MAP: dict[str, tuple[str, str]] = {
    "dictionary": ("d", "dictionary"),
    "computer science": ("cs", "computer_science"),
    "geology": ("geo", "geology"),
    "fundamental adminstrative": ("fa", "fundamental_administrative"),
    "fundamental administrative": ("fa", "fundamental_administrative"),
    "education": ("edu", "education"),
    "sociology": ("soc", "sociology"),
    "archeology": ("arc", "archeology"),
    "archaeology": ("arc", "archeology"),
}

# Previous bihung LETTER_TO_SLUG omitted ओ, ऊ, ऐ, ठ, ढ (dropping 37 dictionary words)
_UPSTREAM_MISSING_LETTERS = frozenset({"ओ", "ऊ", "ऐ", "ठ", "ढ"})

SCHEMA_PATH = Path(__file__).with_name("lexicon_schema.json")


def _bihung_id(word: str, short_source: str, attempt: int = 0) -> str:
    """Replicate upstream `bihungorg/bihung` SHA-256 base64url[:8] ID scheme."""
    raw = f"{word}\x00{short_source}" if attempt == 0 else f"{word}\x00{short_source}\x00{attempt}"
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")[:8]


def _sense_id(word: str, source_code: str, bodo_glosses: list[str], english_glosses: list[str]) -> str:
    """Content-addressed stable ID distinguishing real homograph senses."""
    payload = json.dumps(
        [word, source_code, bodo_glosses, english_glosses],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _clean_gloss_list(values: list[Any] | None, *, bodo: bool) -> list[str]:
    """Clean, normalize, strip placeholders (`xxx`), and dedupe preserving order."""
    out: list[str] = []
    seen: set[str] = set()
    for item in values or []:
        if not isinstance(item, str):
            continue
        cleaned = normalize_bodo(item) if bodo else clean_unicode(item)
        if not cleaned or "xxx" in cleaned.lower():
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


@dataclass(frozen=True, slots=True)
class BuildManifest:
    """Deterministic provenance & quality audit summary for a lexicon build."""

    source_data_sha256: str
    source_roman_sha256: str | None
    raw_entries: int
    dropped_empty_word: int
    dropped_empty_glosses: int
    dropped_entries: list[dict[str, Any]]
    exact_duplicates_collapsed: int
    output_entries: int
    dictionary_entries: int
    glossary_entries: int
    homograph_groups: int
    homograph_entries: int
    apostrophes_canonicalized_headwords: int
    apostrophes_canonicalized_glosses: int
    missing_upstream_letters_recovered: int
    dictionary_missing_slug: int
    roman_entries_input: int
    roman_matched: int
    roman_orphans_dropped: int
    source_counts: dict[str, int]
    license: str = "CC-BY-SA-4.0"


def clean_bihung_records(
    data_path: Path,
    roman_path: Path | None = None,
) -> tuple[list[dict[str, Any]], BuildManifest]:
    """Load, normalize, deduplicate exact dupes (preserving homographs), and audit bihung."""
    data_sha = _file_sha256(data_path)
    raw_payload = json.loads(data_path.read_text(encoding="utf-8"))
    raw_words = raw_payload["words"] if isinstance(raw_payload, dict) else raw_payload

    roman_map: dict[str, list[str]] = {}
    roman_sha: str | None = None
    if roman_path is not None and roman_path.exists():
        roman_sha = _file_sha256(roman_path)
        raw_roman = json.loads(roman_path.read_text(encoding="utf-8"))
        for k, v in raw_roman.items():
            if isinstance(v, list):
                cleaned_r = [clean_unicode(x) for x in v if isinstance(x, str) and x.strip()]
                if cleaned_r:
                    roman_map[str(k)] = cleaned_r

    seen_bihung_ids: set[str] = set()
    active_bihung_ids: set[str] = set()
    seen_exact: set[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = set()

    dropped_empty_word = 0
    dropped_empty_glosses = 0
    dropped_entries: list[dict[str, Any]] = []
    exact_dupes = 0
    apos_hw_count = 0
    apos_gloss_count = 0
    recovered_letters = 0
    dict_missing_slug = 0
    roman_matched = 0

    staged: list[dict[str, Any]] = []

    for row in raw_words:
        raw_word = row.get("word")
        if not isinstance(raw_word, str) or not raw_word.strip():
            dropped_empty_word += 1
            dropped_entries.append({"id": str(row.get("id", "")), "reason": "empty_word"})
            continue

        raw_source = str(row.get("s", "")).strip()
        if raw_source not in SOURCE_MAP:
            raise ValueError(f"Unknown source label in bihung data.json: {raw_source!r}")
        source_code, source_name = SOURCE_MAP[raw_source]
        headword_lang = "brx" if source_code == "d" else "en"

        # Match upstream bihung ID allocation order so data-roman.json stays aligned.
        attempt = 0
        while True:
            bid = _bihung_id(raw_word, source_code, attempt)
            if bid not in seen_bihung_ids:
                break
            attempt += 1
        seen_bihung_ids.add(bid)

        raw_b = row.get("b") or []
        bodo_glosses = _clean_gloss_list(raw_b, bodo=True)
        english_glosses = _clean_gloss_list(row.get("e") or [], bodo=False)

        if not bodo_glosses and not english_glosses:
            dropped_empty_glosses += 1
            dropped_entries.append(
                {
                    "id": str(row.get("id", "")),
                    "bihung_id": bid,
                    "word": raw_word.strip(),
                    "source": source_name,
                    "reason": "empty_glosses",
                }
            )
            continue

        active_bihung_ids.add(bid)

        # Track apostrophe fixes inside Bodo glosses
        for orig_b in raw_b:
            if isinstance(orig_b, str) and orig_b.strip():
                norm_b = normalize_bodo(orig_b)
                if BODO_APOSTROPHE in norm_b and BODO_APOSTROPHE not in orig_b:
                    apos_gloss_count += 1

        word_raw_clean = raw_word.strip()
        word_canon = normalize_bodo(word_raw_clean) if headword_lang == "brx" else clean_unicode(word_raw_clean)
        apos_changed = (
            headword_lang == "brx"
            and BODO_APOSTROPHE in word_canon
            and BODO_APOSTROPHE not in word_raw_clean
        )
        if apos_changed:
            apos_hw_count += 1

        # Exact-duplicate collapsing (preserves distinct homograph senses!)
        dedup_key = (word_canon, source_code, tuple(bodo_glosses), tuple(english_glosses))
        if dedup_key in seen_exact:
            exact_dupes += 1
            continue
        seen_exact.add(dedup_key)

        letter_slug: str | None = None
        if headword_lang == "brx":
            letter_slug = bodo_letter_slug(word_canon)
            if letter_slug is None:
                dict_missing_slug += 1
            elif word_canon[0] in _UPSTREAM_MISSING_LETTERS:
                recovered_letters += 1

        roman_translit = roman_map.get(bid, [])
        if roman_translit:
            roman_matched += 1

        staged.append(
            {
                "sense_id": _sense_id(word_canon, source_code, bodo_glosses, english_glosses),
                "bihung_id": bid,
                "raw_id": str(row.get("id", "")),
                "word": word_canon,
                "word_raw": word_raw_clean,
                "headword_lang": headword_lang,
                "source_code": source_code,
                "source_name": source_name,
                "bodo_glosses": bodo_glosses,
                "english_glosses": english_glosses,
                "roman_translit": roman_translit,
                "letter_slug": letter_slug,
                "apostrophe_canonicalized": apos_changed,
                "license": "CC-BY-SA-4.0",
            }
        )

    # Sort deterministically by (source_code, word, raw_id) and compute homograph metadata
    staged.sort(key=lambda r: (r["source_code"], r["word"], r["raw_id"]))

    group_totals: Counter[tuple[str, str]] = Counter((r["word"], r["source_code"]) for r in staged)
    group_seen: Counter[tuple[str, str]] = Counter()
    records: list[dict[str, Any]] = []
    source_counts: Counter[str] = Counter()

    for r in staged:
        gk = (r["word"], r["source_code"])
        group_seen[gk] += 1
        total = group_totals[gk]
        rec = {
            **r,
            "sense_index": group_seen[gk],
            "sense_count": total,
            "is_homograph": total > 1,
        }
        records.append(rec)
        source_counts[rec["source_name"]] += 1

    # Handle any rare sense_id collision deterministically (should be zero after exact dedupe)
    seen_sids: set[str] = set()
    for rec in records:
        if rec["sense_id"] in seen_sids:
            rec["sense_id"] = hashlib.sha256(
                f"{rec['sense_id']}:{rec['raw_id']}".encode()
            ).hexdigest()[:12]
        seen_sids.add(rec["sense_id"])

    homograph_groups = sum(1 for c in group_totals.values() if c > 1)
    homograph_entries = sum(c for c in group_totals.values() if c > 1)
    dict_count = sum(1 for r in records if r["source_code"] == "d")
    roman_orphans = len(set(roman_map.keys()) - active_bihung_ids)

    manifest = BuildManifest(
        source_data_sha256=data_sha,
        source_roman_sha256=roman_sha,
        raw_entries=len(raw_words),
        dropped_empty_word=dropped_empty_word,
        dropped_empty_glosses=dropped_empty_glosses,
        dropped_entries=dropped_entries,
        exact_duplicates_collapsed=exact_dupes,
        output_entries=len(records),
        dictionary_entries=dict_count,
        glossary_entries=len(records) - dict_count,
        homograph_groups=homograph_groups,
        homograph_entries=homograph_entries,
        apostrophes_canonicalized_headwords=apos_hw_count,
        apostrophes_canonicalized_glosses=apos_gloss_count,
        missing_upstream_letters_recovered=recovered_letters,
        dictionary_missing_slug=dict_missing_slug,
        roman_entries_input=len(roman_map),
        roman_matched=roman_matched,
        roman_orphans_dropped=roman_orphans,
        source_counts=dict(sorted(source_counts.items())),
    )
    return records, manifest


def validate_records(records: list[dict[str, Any]]) -> None:
    """Validate all cleaned records against lexicon_schema.json (requires jsonschema)."""
    import jsonschema

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = []
    for idx, rec in enumerate(records):
        for err in validator.iter_errors(rec):
            errors.append(f"record[{idx}] ({rec.get('raw_id')}): {err.message}")
            if len(errors) >= 10:
                break
        if len(errors) >= 10:
            break
    if errors:
        raise ValueError("Lexicon schema validation failed:\n" + "\n".join(errors))


def export_jsonl(records: list[dict[str, Any]], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
    return out_path


def export_parquet(records: list[dict[str, Any]], out_path: Path) -> Path:
    """Write Hugging Face-ready typed Parquet with ZSTD compression (requires pyarrow)."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    schema = pa.schema(
        [
            ("sense_id", pa.string()),
            ("bihung_id", pa.string()),
            ("raw_id", pa.string()),
            ("word", pa.string()),
            ("word_raw", pa.string()),
            ("headword_lang", pa.string()),
            ("source_code", pa.string()),
            ("source_name", pa.string()),
            ("bodo_glosses", pa.list_(pa.string())),
            ("english_glosses", pa.list_(pa.string())),
            ("roman_translit", pa.list_(pa.string())),
            ("letter_slug", pa.string()),
            ("sense_index", pa.int32()),
            ("sense_count", pa.int32()),
            ("is_homograph", pa.bool_()),
            ("apostrophe_canonicalized", pa.bool_()),
            ("license", pa.string()),
        ]
    )
    columns = {name: [r[name] for r in records] for name in schema.names}
    table = pa.table(columns, schema=schema)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out_path, compression="zstd")
    return out_path


def export_sqlite(records: list[dict[str, Any]], out_path: Path) -> Path:
    """Write indexed offline SQLite database with FTS5 full-text search."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    conn = sqlite3.connect(out_path)
    try:
        conn.executescript(
            """
            PRAGMA journal_mode = OFF;
            PRAGMA synchronous = OFF;

            CREATE TABLE entries (
                sense_id TEXT PRIMARY KEY,
                bihung_id TEXT NOT NULL,
                raw_id TEXT NOT NULL,
                word TEXT NOT NULL,
                word_raw TEXT NOT NULL,
                headword_lang TEXT NOT NULL,
                source_code TEXT NOT NULL,
                source_name TEXT NOT NULL,
                bodo_glosses_json TEXT NOT NULL,
                english_glosses_json TEXT NOT NULL,
                roman_translit_json TEXT NOT NULL,
                letter_slug TEXT,
                sense_index INTEGER NOT NULL,
                sense_count INTEGER NOT NULL,
                is_homograph INTEGER NOT NULL,
                apostrophe_canonicalized INTEGER NOT NULL,
                license TEXT NOT NULL
            );

            CREATE INDEX idx_entries_word ON entries(word);
            CREATE INDEX idx_entries_bihung_id ON entries(bihung_id);
            CREATE INDEX idx_entries_source ON entries(source_code);
            CREATE INDEX idx_entries_letter ON entries(letter_slug);

            CREATE VIRTUAL TABLE entries_fts USING fts5(
                sense_id UNINDEXED,
                word,
                word_raw,
                roman_text,
                bodo_text,
                english_text,
                tokenize = 'unicode61 remove_diacritics 0'
            );
            """
        )

        entry_rows = [
            (
                r["sense_id"],
                r["bihung_id"],
                r["raw_id"],
                r["word"],
                r["word_raw"],
                r["headword_lang"],
                r["source_code"],
                r["source_name"],
                json.dumps(r["bodo_glosses"], ensure_ascii=False),
                json.dumps(r["english_glosses"], ensure_ascii=False),
                json.dumps(r["roman_translit"], ensure_ascii=False),
                r["letter_slug"],
                r["sense_index"],
                r["sense_count"],
                int(r["is_homograph"]),
                int(r["apostrophe_canonicalized"]),
                r["license"],
            )
            for r in records
        ]
        fts_rows = [
            (
                r["sense_id"],
                r["word"],
                r["word_raw"],
                " ".join(r["roman_translit"]),
                " ; ".join(r["bodo_glosses"]),
                " ; ".join(r["english_glosses"]),
            )
            for r in records
        ]
        conn.executemany(
            "INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            entry_rows,
        )
        conn.executemany(
            "INSERT INTO entries_fts VALUES (?,?,?,?,?,?)",
            fts_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return out_path


def build_bihung_lexicon(
    source_dir: Path,
    output_dir: Path,
    *,
    formats: tuple[str, ...] = ("jsonl", "parquet", "sqlite"),
    validate: bool = True,
) -> tuple[BuildManifest, dict[str, Path]]:
    """Run full bihung → clean ML-ready lexicon export pipeline."""
    data_path = source_dir / "data.json"
    if not data_path.exists():
        raise FileNotFoundError(f"Expected data.json inside {source_dir}")
    roman_cand = source_dir / "data-roman.json"
    roman_path = roman_cand if roman_cand.exists() else None

    records, manifest = clean_bihung_records(data_path, roman_path)
    if validate:
        validate_records(records)

    output_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    if "jsonl" in formats:
        written["jsonl"] = export_jsonl(records, output_dir / "bihung_brx_en.jsonl")
    if "parquet" in formats:
        written["parquet"] = export_parquet(records, output_dir / "bihung_brx_en.parquet")
    if "sqlite" in formats:
        written["sqlite"] = export_sqlite(records, output_dir / "bihung_brx_en.sqlite")

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(asdict(manifest), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    written["manifest"] = manifest_path
    return manifest, written
