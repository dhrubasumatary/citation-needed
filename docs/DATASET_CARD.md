---
language:
  - brx
  - eng
license: cc-by-sa-4.0
task_categories:
  - translation
  - text-retrieval
  - feature-extraction
task_ids:
  - bilingual-lexicon-lookup
  - transliteration
tags:
  - bodo
  - brx
  - devanagari
  - romanized-bodo
  - lexicon
  - dictionary
  - low-resource
  - northeast-india
  - indic
size_categories:
  - 10K<n<100K
pretty_name: Bihung v2 — Bodo–English Lexical Commons
source_datasets:
  - original
configs:
  - config_name: default
    data_files:
      - split: train
        path: bihung_brx_en.parquet
---

# Dataset Card: Bihung v2 — Bodo–English Lexical Commons

Cleaned, schema-validated, ML-ready Bodo (`brx`, Devanagari + Romanized transliteration) ↔ English (`eng`) lexical commons built deterministically from [`bihungorg/bihung`](https://bihung.org) via `citation-needed build-lexicon`.

> **License Warning (`CC-BY-SA-4.0`):** While the `citation-needed` pipeline code is **MIT**, the output dataset (`artifacts/lexicon/*`) is **CC BY-SA 4.0**. Redistribution, adaptation, or inclusion of derived lexical artifacts must preserve attribution to **`bihung.org`** and **Bodo Sahitya Sabha** and comply with ShareAlike obligations. Do **not** merge this dataset into closed-weight commercial training corpora without legal review of ShareAlike implications. See [LICENSING.md](LICENSING.md).

---

## Dataset Summary

- **Languages:** Bodo (`brx` / `brx_Deva`, with optional Roman transliteration) and English (`eng`).
- **Source baseline:** Raw upstream `bihung/data.json` baseline contains **31,305 entries** across a Bodo-headword dictionary (`d`) and English-headword subject-wise glossaries (`cs`, `geo`, `fa`, `edu`, `soc`, `arc`).
- **Exact build counts:** Generated outputs are git-ignored and rebuilt deterministically. Every run of `citation-needed build-lexicon` writes exact input/output SHA-256 hashes and audit counters—including `raw_entries`, `dropped_empty_word`, `dropped_empty_glosses`, `dropped_entries`, `exact_duplicates_collapsed`, `output_entries`, `dictionary_entries`, `glossary_entries`, `homograph_groups`, `homograph_entries`, `apostrophes_canonicalized_headwords`, `apostrophes_canonicalized_glosses`, `missing_upstream_letters_recovered`, `dictionary_missing_slug`, `roman_entries_input`, `roman_matched`, `roman_orphans_dropped`, and `source_counts`—to **`artifacts/lexicon/manifest.json`**.
- **Output formats:**
  - `bihung_brx_en.jsonl` — compact UTF-8 JSON Lines (one validated record per line).
  - `bihung_brx_en.parquet` — typed PyArrow Parquet with **ZSTD** compression (Hugging Face-ready).
  - `bihung_brx_en.sqlite` — indexed SQLite database with `entries` table (indexes on `word`, `bihung_id`, `source_code`, `letter_slug`) and **`entries_fts`** FTS5 full-text search virtual table (`tokenize = 'unicode61 remove_diacritics 0'` to preserve Indic combining marks and diacritics).
  - `manifest.json` — deterministic provenance and quality audit summary.

---

## Provenance & Attribution

- **Upstream digital repository:** [`bihungorg/bihung`](https://github.com/bihungorg/bihung) ([https://bihung.org](https://bihung.org)) — specifically `data.json` and optional `data-roman.json`.
- **Primary published sources:** The *Bodo–English–Hindi Dictionary* and subject-wise glossary books published by the **Bodo Sahitya Sabha**.
- **Upstream licensing:** `data.json` and `data-roman.json` are released under **CC BY-SA 4.0** (code in `bihungorg/bihung` is MIT; its bundled ONNX transliteration model is Apache 2.0 and is **not** ingested by this pipeline).

### Source Category Mapping

| Raw `s` field in `data.json` | `source_code` | `source_name` | `headword_lang` |
| --- | --- | --- | --- |
| `dictionary` | `d` | `dictionary` | `brx` |
| `computer science` | `cs` | `computer_science` | `en` |
| `geology` | `geo` | `geology` | `en` |
| `fundamental adminstrative` *(typo fixed)* / `fundamental administrative` | `fa` | `fundamental_administrative` | `en` |
| `education` | `edu` | `education` | `en` |
| `sociology` | `soc` | `sociology` | `en` |
| `archeology` / `archaeology` | `arc` | `archeology` | `en` |

Unknown source labels raise a hard `ValueError` rather than failing silently.

---

## Cleaning Transformations

Implemented reproducibly in [`src/citation_needed/data/bihung.py`](../src/citation_needed/data/bihung.py) and [`src/citation_needed/normalize/bodo.py`](../src/citation_needed/normalize/bodo.py):

1. **Unicode hygiene & gloss cleanup:**
   - Applies NFC normalization and drops stray invisible/control characters (BOM, zero-width space, soft hyphen, edge joiners) while preserving meaningful word-internal `ZWJ` (`U+200D`) and `ZWNJ` (`U+200C`).
   - Collapses excess whitespace, repairs ASCII pipe (`|` / `||`) used as danda next to Devanagari characters, strips placeholder strings containing `xxx` (case-insensitive), and deduplicates glosses while preserving order.
2. **Bodo apostrophe canonicalization (`U+02BC`) preserving `word_raw`:**
   - Rewrites variant apostrophes (`'`, `’`, `‘`, `ʻ`, `` ` ``, `′`) attached internally or at the end of Devanagari words to canonical `ʼ` (`U+02BC`, *Modifier Letter Apostrophe*, e.g. `बरʼ`).
   - Protects paired single-quoted Devanagari spans (e.g. `'क'`) and leaves English contractions untouched.
   - Preserves the stripped original string in `word_raw` and records whether canonicalization occurred in `apostrophe_canonicalized`.
3. **Dropping empty rows:**
   - Drops entries with missing/blank `word` (`dropped_empty_word`) and entries whose cleaned `bodo_glosses` and `english_glosses` are both empty (`dropped_empty_glosses`). Every dropped entry and reason is logged in `manifest.json` under `dropped_entries`.
4. **Exact-duplicate collapse preserving homographs:**
   - Collapses records only when the full tuple `(word_canon, source_code, tuple(bodo_glosses), tuple(english_glosses))` matches identically.
   - Distinct senses sharing the same `(word, source_code)` are **preserved** as separate entries with sequential `sense_index`, group `sense_count`, `is_homograph = true`, and distinct content-addressed 12-hex-char `sense_id` values.
5. **Recovering 5 missing Devanagari initial slugs (`ओ`, `ऊ`, `ऐ`, `ठ`, `ढ`):**
   - Upstream `bihungorg/bihung`'s `LETTER_TO_SLUG` omitted `ओ` (`o`), `ऊ` (`uu`), `ऐ` (`ai`), `ठ` (`ttha`), and `ढ` (`ddha`). `BODO_LETTER_TO_SLUG` restores all 5 slugs (plus multi-char prefixes `क्ष`, `ड़`, `ढ़`, `अं`), and `manifest.json` counts recovered entries in `missing_upstream_letters_recovered`.
6. **Aligning Roman transliterations & stripping orphan Roman IDs:**
   - Replicates upstream `bihungorg/bihung`'s SHA-256 base64url[:8] ID allocation order so `data-roman.json` stays aligned.
   - Drops keys in `data-roman.json` that do not match any active retained entry (`roman_orphans_dropped` in `manifest.json`).
7. **Upstream source typo fix:**
   - Normalizes raw source label `"fundamental adminstrative"` → `source_code: "fa"`, `source_name: "fundamental_administrative"` (and `"archaeology"` / `"archeology"` → `"arc"`, `"archeology"`).
8. **Deterministic sorting & schema validation:**
   - Records are sorted deterministically by `(source_code, word, raw_id)` and validated against JSON Schema Draft 2020-12 ([`lexicon_schema.json`](../src/citation_needed/data/lexicon_schema.json), `additionalProperties: false`).

---

## Schema

All 17 fields are required (`additionalProperties: false`):

| Field | Type (JSON / Parquet) | Description |
| --- | --- | --- |
| `sense_id` | `string` (10–16 chars; 12-hex SHA-256 prefix) | Content-addressed stable identifier distinguishing real homograph senses. |
| `bihung_id` | `string` (`^[A-Za-z0-9_-]{8}$`) | Upstream `bihungorg/bihung` SHA-256 base64url[:8] ID for traceability and Roman alignment. |
| `raw_id` | `string` | Original `id` field from upstream `data.json`. |
| `word` | `string` | Canonicalized headword (Bodo-normalized for `brx`, Unicode-cleaned for `en`). |
| `word_raw` | `string` | Original trimmed headword prior to canonicalization (retains pre-`U+02BC` apostrophes). |
| `headword_lang` | `"brx" \| "en"` | `brx` for dictionary (`d`), `en` for subject-wise glossaries. |
| `source_code` | `"d" \| "cs" \| "geo" \| "fa" \| "edu" \| "soc" \| "arc"` | Normalized short source code. |
| `source_name` | enum string | `dictionary`, `computer_science`, `geology`, `fundamental_administrative`, `education`, `sociology`, or `archeology`. |
| `bodo_glosses` | `list[string]` | Cleaned, normalized, deduplicated Bodo glosses. |
| `english_glosses` | `list[string]` | Cleaned, deduplicated English glosses. |
| `roman_translit` | `list[string]` | Matched Latin transliteration candidates from `data-roman.json` (empty list if absent). |
| `letter_slug` | `string \| null` | Devanagari initial URL slug for `brx` headwords; `null` for `en` glossaries or unmapped initials. |
| `sense_index` | `int32` (≥ 1) | 1-based position within the `(word, source_code)` homograph group. |
| `sense_count` | `int32` (≥ 1) | Total distinct senses sharing `(word, source_code)`. |
| `is_homograph` | `bool` | `true` when `sense_count > 1`. |
| `apostrophe_canonicalized` | `bool` | `true` when `word` gained `U+02BC` during normalization where `word_raw` lacked it. |
| `license` | `"CC-BY-SA-4.0"` (const) | Entry-level license tag enforcing downstream firewall visibility. |

---

## Reproducing the Build

```bash
citation-needed build-lexicon \
  --source-dir /path/to/bihung \
  --out-dir artifacts/lexicon \
  --formats jsonl,parquet,sqlite
```

Check `artifacts/lexicon/manifest.json` after every build to record exact hashes and row-level transformation counts for papers, model cards, or audit trails.

---

## Required Attribution

When redistributing or citing this dataset, include:

> Bodo–English lexical data derived from **bihung.org** (`bihungorg/bihung`) and publications of the **Bodo Sahitya Sabha** (*Bodo–English–Hindi Dictionary* and subject-wise glossaries), cleaned and formatted by `citation-needed` and redistributed under **CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/).

---

## Known Limitations

- **No lexical tone diacritics:** Bodo is a tonal language (high vs low tone contrasts). Standard Devanagari orthography—and upstream `bihungorg/bihung` data—does not mark tone diacritics, so minimal pairs differing only in tone can surface as apparent homographs.
- **ShareAlike (`CC-BY-SA-4.0`) constraint:** The ShareAlike clause can complicate or prohibit inclusion inside closed-weight proprietary models, closed APIs, or mixed commercial datasets unless downstream obligations are met or separately cleared by legal counsel.
- **No direct Assamese (`as`) glosses:** The lexicon covers `brx ↔ eng` only; it is not a `brx ↔ as` parallel corpus.
- **Upstream dictionary/glossary noise:** While placeholders (`xxx`), empty rows, exact duplicates, and apostrophe drift are cleaned automatically, rare OCR typos or outdated glossary terms inherited from print sources may remain until corrected upstream at `bihungorg/bihung`.
- **Roman transliterations are unverified:** Entries in `data-roman.json` originate from automated transliteration rather than uniform native orthographic standardization; treat them as search/retrieval aids rather than gold spelling.
