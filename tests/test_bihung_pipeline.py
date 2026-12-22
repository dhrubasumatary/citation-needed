"""Tests for the reproducible bihungorg/bihung cleaning and export pipeline."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from citation_needed.data.bihung import (
    _bihung_id,
    build_bihung_lexicon,
    clean_bihung_records,
    export_jsonl,
    export_parquet,
    export_sqlite,
    validate_records,
)
from citation_needed.normalize.bodo import BODO_APOSTROPHE


def _write_synthetic_bihung(source_dir: Path) -> tuple[Path, Path]:
    """Create miniature synthetic data.json and data-roman.json exercising all edge cases."""
    source_dir.mkdir(parents=True, exist_ok=True)
    words = [
        # Dropped: empty word
        {"id": "drop-1", "word": "   ", "s": "dictionary", "b": ["बे"], "e": ["empty word"]},
        # Dropped: empty glosses after stripping xxx placeholder and whitespace
        {
            "id": "drop-2",
            "word": "मोनसे",
            "s": "dictionary",
            "b": ["  xxx  "],
            "e": ["   ", "XXX placeholder"],
        },
        # Apostrophe canonicalization (headword + gloss), whitespace strip, xxx strip
        {
            "id": "d-1",
            "word": "  बर'  ",
            "s": "dictionary",
            "b": ["  बर' मानसि  ", "xxx", "बर' मानसि"],
            "e": ["  Bodo person  ", "XXX", "  Bodo person  "],
        },
        # Exact duplicate of d-1 (after normalization) — should be collapsed
        {
            "id": "d-1-dup",
            "word": "बर'",
            "s": "dictionary",
            "b": ["बर' मानसि"],
            "e": ["Bodo person"],
        },
        # Distinct homograph sense 1
        {
            "id": "d-h1",
            "word": "जाय",
            "s": "dictionary",
            "b": ["जानाय"],
            "e": ["  place  "],
        },
        # Distinct homograph sense 2
        {
            "id": "d-h2",
            "word": "जाय",
            "s": "dictionary",
            "b": ["सोर"],
            "e": ["who"],
        },
        # Previously missing Devanagari initial ओ (should recover slug 'o')
        {
            "id": "d-o1",
            "word": "ओख्रा",
            "s": "dictionary",
            "b": ["ओख्रा गोनां"],
            "e": ["skyward"],
        },
        # Upstream typo 'fundamental adminstrative' -> 'fundamental_administrative'
        {
            "id": "fa-1",
            "word": "Act",
            "s": "fundamental adminstrative",
            "b": ["  आइन  "],
            "e": ["  law  "],
        },
    ]

    # Note: upstream bihung ID allocation uses raw_word (before strip) + source_code.
    # d-1 has attempt=0, d-1-dup collides and gets attempt=1, d-o1 gets attempt=0.
    bid_boro = _bihung_id("  बर'  ", "d", 0)
    bid_okhra = _bihung_id("ओख्रा", "d", 0)
    bid_dropped = _bihung_id("मोनसे", "d", 0)

    roman = {
        bid_boro: ["bwro", "  boro  "],
        bid_okhra: ["okhra"],
        bid_dropped: ["mwnse"],  # orphan because entry dropped for empty glosses
        "ORPHAN01": ["ghost"],  # completely absent ID -> orphan dropped
    }

    data_path = source_dir / "data.json"
    roman_path = source_dir / "data-roman.json"
    data_path.write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    roman_path.write_text(json.dumps(roman, ensure_ascii=False), encoding="utf-8")
    return data_path, roman_path


class TestCleanBihungRecords:
    def test_cleaning_dedup_homographs_and_manifest(self, tmp_path: Path) -> None:
        data_path, roman_path = _write_synthetic_bihung(tmp_path / "raw")
        records, manifest = clean_bihung_records(data_path, roman_path)

        assert manifest.raw_entries == 8
        assert manifest.dropped_empty_word == 1
        assert manifest.dropped_empty_glosses == 1
        assert manifest.exact_duplicates_collapsed == 1
        assert manifest.output_entries == 5
        assert manifest.dictionary_entries == 4
        assert manifest.glossary_entries == 1
        assert manifest.homograph_groups == 1
        assert manifest.homograph_entries == 2
        assert manifest.apostrophes_canonicalized_headwords >= 1
        assert manifest.apostrophes_canonicalized_glosses >= 1
        assert manifest.missing_upstream_letters_recovered == 1
        assert manifest.dictionary_missing_slug == 0
        assert manifest.roman_entries_input == 4
        assert manifest.roman_matched == 2
        assert manifest.roman_orphans_dropped == 2
        assert manifest.license == "CC-BY-SA-4.0"

        by_raw_id = {r["raw_id"]: r for r in records}

        # Dropped entries absent
        assert "drop-1" not in by_raw_id
        assert "drop-2" not in by_raw_id
        # Exact duplicate collapsed
        assert "d-1-dup" not in by_raw_id

        # Apostrophe canonicalization keeps word_raw intact; xxx & whitespace stripped
        boro = by_raw_id["d-1"]
        assert boro["word"] == f"बर{BODO_APOSTROPHE}"
        assert boro["word_raw"] == "बर'"
        assert boro["apostrophe_canonicalized"] is True
        assert boro["bodo_glosses"] == [f"बर{BODO_APOSTROPHE} मानसि"]
        assert boro["english_glosses"] == ["Bodo person"]
        assert boro["roman_translit"] == ["bwro", "boro"]
        assert boro["is_homograph"] is False
        assert boro["sense_index"] == 1
        assert boro["sense_count"] == 1

        # Distinct homographs preserved with sense metadata and unique sense_ids
        h1, h2 = by_raw_id["d-h1"], by_raw_id["d-h2"]
        assert h1["word"] == h2["word"] == "जाय"
        assert h1["sense_id"] != h2["sense_id"]
        assert h1["is_homograph"] is True and h2["is_homograph"] is True
        assert h1["sense_count"] == 2 and h2["sense_count"] == 2
        assert sorted([h1["sense_index"], h2["sense_index"]]) == [1, 2]
        assert h1["english_glosses"] == ["place"]
        assert h2["english_glosses"] == ["who"]

        # Previously dropped Devanagari initial ओ recovered
        okhra = by_raw_id["d-o1"]
        assert okhra["letter_slug"] == "o"
        assert okhra["roman_translit"] == ["okhra"]

        # Source typo normalized
        fa = by_raw_id["fa-1"]
        assert fa["source_code"] == "fa"
        assert fa["source_name"] == "fundamental_administrative"
        assert fa["headword_lang"] == "en"
        assert fa["bodo_glosses"] == ["आइन"]
        assert fa["english_glosses"] == ["law"]
        assert fa["letter_slug"] is None

    def test_idempotency_across_two_runs(self, tmp_path: Path) -> None:
        data_path, roman_path = _write_synthetic_bihung(tmp_path / "raw")
        rec1, man1 = clean_bihung_records(data_path, roman_path)
        rec2, man2 = clean_bihung_records(data_path, roman_path)
        assert rec1 == rec2
        assert man1 == man2

    def test_unknown_source_raises(self, tmp_path: Path) -> None:
        data_path = tmp_path / "data.json"
        data_path.write_text(
            json.dumps({"words": [{"id": "x1", "word": "a", "s": "unknown_src", "b": [], "e": ["a"]}]}),
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="Unknown source label"):
            clean_bihung_records(data_path)

    def test_build_missing_data_json_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="data.json"):
            build_bihung_lexicon(tmp_path / "empty", tmp_path / "out", validate=False)


class TestLexiconValidationAndExports:
    def test_validate_records(self, tmp_path: Path) -> None:
        pytest.importorskip("jsonschema")
        data_path, roman_path = _write_synthetic_bihung(tmp_path / "raw")
        records, _ = clean_bihung_records(data_path, roman_path)
        validate_records(records)

        bad = [{**records[0], "license": "MIT"}]
        with pytest.raises(ValueError, match="Lexicon schema validation failed"):
            validate_records(bad)

    def test_export_jsonl(self, tmp_path: Path) -> None:
        data_path, roman_path = _write_synthetic_bihung(tmp_path / "raw")
        records, _ = clean_bihung_records(data_path, roman_path)
        out = export_jsonl(records, tmp_path / "out" / "lex.jsonl")
        assert out.exists()

        loaded = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        assert loaded == records

    def test_export_parquet(self, tmp_path: Path) -> None:
        pq = pytest.importorskip("pyarrow.parquet")
        data_path, roman_path = _write_synthetic_bihung(tmp_path / "raw")
        records, _ = clean_bihung_records(data_path, roman_path)
        out = export_parquet(records, tmp_path / "out" / "lex.parquet")
        assert out.exists()

        table = pq.read_table(out)
        assert table.num_rows == len(records)
        assert table.column("word").to_pylist() == [r["word"] for r in records]
        assert table.column("is_homograph").to_pylist() == [r["is_homograph"] for r in records]

    def test_export_sqlite_and_fts5_search(self, tmp_path: Path) -> None:
        data_path, roman_path = _write_synthetic_bihung(tmp_path / "raw")
        records, _ = clean_bihung_records(data_path, roman_path)
        out = export_sqlite(records, tmp_path / "out" / "lex.sqlite")
        assert out.exists()

        conn = sqlite3.connect(out)
        try:
            count = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            assert count == len(records)

            # FTS5 English search
            en_hits = conn.execute(
                "SELECT word, english_text FROM entries_fts WHERE entries_fts MATCH ?",
                ("skyward",),
            ).fetchall()
            assert len(en_hits) == 1
            assert en_hits[0][0] == "ओख्रा"

            # FTS5 Devanagari search
            deva_hits = conn.execute(
                "SELECT word FROM entries_fts WHERE entries_fts MATCH ?",
                ("आइन",),
            ).fetchall()
            assert len(deva_hits) == 1
            assert deva_hits[0][0] == "Act"

            # FTS5 Romanized transliteration search
            roman_hits = conn.execute(
                "SELECT word, roman_text FROM entries_fts WHERE entries_fts MATCH ?",
                ("okhra",),
            ).fetchall()
            assert len(roman_hits) == 1
            assert roman_hits[0][0] == "ओख्रा"

            # FTS5 Homograph search returns both distinct senses
            homo_hits = conn.execute(
                "SELECT sense_id, english_text FROM entries_fts WHERE entries_fts MATCH ?",
                ("जाय",),
            ).fetchall()
            assert len(homo_hits) == 2
        finally:
            conn.close()

    def test_build_bihung_lexicon_deterministic_jsonl(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_synthetic_bihung(src)

        out1 = tmp_path / "out1"
        out2 = tmp_path / "out2"
        m1, w1 = build_bihung_lexicon(src, out1, formats=("jsonl", "sqlite"), validate=False)
        m2, w2 = build_bihung_lexicon(src, out2, formats=("jsonl", "sqlite"), validate=False)

        assert m1 == m2
        assert w1["jsonl"].read_bytes() == w2["jsonl"].read_bytes()
        assert w1["manifest"].read_bytes() == w2["manifest"].read_bytes()
