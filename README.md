# citation-needed

Open-source foundation toolkit for **Assamese (`as` / `asm_Beng`)** and **Bodo (`brx` / `brx_Deva`)** AI: zero-dependency script normalization and purity guards, a reproducible ML-ready Bodo–English lexicon pipeline, tokenizer-tax diagnostics, and the `brx-as-bench` evaluation harness.

`src/`, `tests/`, CI, and CLI code are **MIT licensed**. Derived lexicon artifacts remain **CC BY-SA 4.0**, and the benchmark suite is **CC BY 4.0**. See [docs/LICENSING.md](docs/LICENSING.md) for the full 3-tier license firewall before mixing data into training runs.

---

## Why this exists

Assamese and Bodo are both Eighth Schedule languages of India spoken across Northeast India, yet open AI infrastructure for them remains severely underbuilt as of late 2026:

| Gap | Observed baseline (late 2026) | Why it breaks real systems |
| --- | --- | --- |
| **Bodo model accuracy** | GPT-5 scores **31.6%** on Bodo IndicParam | Frontier reasoning models fail on basic Bodo comprehension and morphology. |
| **Assamese token tax** | Sarvam-1 shows a **2.77×** Assamese token tax vs **1.11×** for Bengali | Same-script Eastern Nagari tokenizers silently subsidize Bengali while multiplying latency and cost for Assamese. |
| **Open Bodo speech** | Mozilla Common Voice `brx` holds **0.06 hours** | Practically zero open community speech for ASR, TTS, or acoustic benchmarking. |
| **Direct `brx ↔ as` parallel data** | **Zero** open, non-gated `brx ↔ as` parallel corpora | Systems are forced to pivot through English or Hindi, compounding error and losing regional semantics. |
| **Corpus hygiene & orthography drift** | Bengali `র` (`U+09B0`) leaking into Assamese; Hindi leaking into Devanagari Bodo; mixed `'`, `’`, and `ʼ` (`U+02BC`) apostrophes; legacy ASCII-encoded DTP mojibake (e.g. Geetanjali, Ramdhenu, KrutiDev) | Exact-match lookups fail, eval splits get polluted, and tokenizers fragment core words. |

`citation-needed` focuses on the unglamorous layer that makes every downstream model and benchmark trustworthy: canonical Unicode, leakage detection, schema-validated lexical data, measurable token parity, and clean licensing boundaries.

---

## What the toolkit includes

- **Zero-dependency core (`citation_needed.normalize`)**:
  - `normalize_assamese`: NFC + invisible-character hygiene, safe Bengali RA (`র`, `U+09B0`) → Assamese RA (`ৰ`, `U+09F0`) rewriting, explicit nukta handling (`decomposed` default / `precomposed` / `preserve`), ASCII pipe → danda (`।` / `॥`) repair. Intentionally preserves `ব` (`U+09AC`, /b/) vs `ৱ` (`U+09F1`, /w/) because Assamese contrasts both.
  - `check_assamese_purity`: Flags Bengali `র` leakage, Bengali-only lexical markers, mixed nukta styles, Devanagari contamination, and legacy DTP/OCR mojibake.
  - `normalize_bodo`: Canonicalizes Bodo Devanagari apostrophes (`'`, `’`, `‘`, `ʻ`, `` ` ``, `′`) to `ʼ` (`U+02BC`, *Modifier Letter Apostrophe*, Unicode Core Spec Ch. 12) while leaving paired single quotes (`'क'`) and English contractions untouched.
  - `detect_bodo_script_mode` & `check_bodo_purity`: Separates `devanagari`, `romanized_bodo` (detecting distinctive `w` = /ɯ/ vowel orthography), `code_mixed`, and `latin_other`; flags apostrophe drift, Hindi-only lexical leakage, Hindi nukta consonants, Bengali-Assamese contamination, and DTP mojibake.
  - `bodo_letter_slug`: Complete Devanagari initial-to-slug mapping (including the 5 letters missing in upstream `bihungorg/bihung`: `ओ`, `ऊ`, `ऐ`, `ठ`, `ढ`).
- **Lexicon pipeline (`citation_needed.data`)**:
  - Reproducible, idempotent cleaner for `bihungorg/bihung` (`data.json` + optional `data-roman.json`) exporting JSONL, ZSTD-compressed Parquet, FTS5-indexed SQLite, and a deterministic `manifest.json` audit report.
- **Audit & token-tax diagnostics (`citation_needed.audit`)**:
  - Batch corpus purity auditing (`plain text` or `.jsonl`).
  - Empirical `tokens_per_word`, `tokens_per_kb`, `bytes_per_token`, and pairwise English parity ratios via `tiktoken` encodings (default: `cl100k_base`, `o200k_base`).
- **Benchmark harness (`citation_needed.bench`)**:
  - Schema validation and JSON prediction scoring (EEE JSON output) for `brx-as-bench`.

---

## Quickstart

Requires **Python 3.11+**.

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[all,dev]"
```

If you only need script normalization and purity guards (zero external dependencies):

```bash
uv pip install -e .
```

Optional extras defined in [pyproject.toml](pyproject.toml):

| Extra | Installs | Enables |
| --- | --- | --- |
| *(none)* | — | `normalize/` and purity guards (`normalize`, `check-purity`, `audit-corpus`) |
| `data` | `pyarrow>=17.0`, `jsonschema>=4.23` | Parquet export & JSON Schema validation (`build-lexicon`) |
| `audit` | `tiktoken>=0.8` | Tokenizer fertility & EN parity ratios (`token-tax`) |
| `bench` | `sacrebleu>=2.4`, `jsonschema>=4.23` | `brx-as-bench` validation & scoring (`validate-bench`, `score-bench`) |
| `all` | `[data,audit,bench]` | All runtime CLI commands |
| `dev` | `pytest>=8.3`, `ruff>=0.8` | Test suite and linting |

---

## CLI Usage

The package exposes the `citation-needed` console script with 7 subcommands.

### 1. `normalize`

Canonicalize Assamese or Bodo text from an inline argument, `--file`, or `stdin`.

```bash
# Assamese: rewrite Bengali র (U+09B0) -> ৰ (U+09F0), canonicalize nukta, fix pipe danda
citation-needed normalize --lang as --nukta-mode decomposed "করি আছো |"

# Bodo: canonicalize variant apostrophes attached to Devanagari words to U+02BC
citation-needed normalize --lang brx "बर' मानसि |"

# Stream from a file
citation-needed normalize --lang as --nukta-mode precomposed --file input.txt
```

### 2. `check-purity`

Emit a JSON purity report for a single text sample. Exits `0` if `purity_score >= --min-score`, otherwise `1` (useful as a CI or pipeline gate).

```bash
citation-needed check-purity --lang as --min-score 0.90 "অসমীয়া ভাষা আৰু সংস্কৃতি।"
citation-needed check-purity --lang brx --file sample.txt
```

### 3. `audit-corpus`

Run batch script-purity, cross-language leakage, and legacy DTP mojibake checks across a plain-text file or a `.jsonl` corpus.

```bash
# Plain-text corpus (one sample per line)
citation-needed audit-corpus --lang as --input corpus_as.txt

# JSONL corpus targeting a specific field (default: text)
citation-needed audit-corpus --lang brx --input corpus_brx.jsonl --field sentence
```

### 4. `build-lexicon`

Clean upstream `bihungorg/bihung` (`data.json` and optional `data-roman.json`), validate every record against [`lexicon_schema.json`](src/citation_needed/data/lexicon_schema.json), and export ML-ready artifacts plus `manifest.json`.

```bash
citation-needed build-lexicon \
  --source-dir /path/to/bihung \
  --out-dir artifacts/lexicon \
  --formats jsonl,parquet,sqlite
```

Pass `--no-validate` only if skipping JSON Schema validation during local debugging. See [docs/DATASET_CARD.md](docs/DATASET_CARD.md) for provenance, transformations, and schema details.

### 5. `token-tax`

Measure `tokens_per_word`, `tokens_per_kb`, `bytes_per_token`, and pairwise English parity ratios across aligned parallel JSONL rows (`{en, as, brx}`).

```bash
citation-needed token-tax \
  --input parallel_en_as_brx.jsonl \
  --encodings cl100k_base,o200k_base \
  --langs en,as,brx
```

### 6. `validate-bench`

Validate `brx-as-bench` JSONL files against the benchmark schema.

```bash
citation-needed validate-bench --dir benchmarks/brx-as-bench
```

### 7. `score-bench`

Score model predictions JSONL against gold items and emit an EEE JSON report (to `stdout` or `--out`).

```bash
citation-needed score-bench \
  --gold benchmarks/brx-as-bench/gold.jsonl \
  --preds eval_results/model_preds.jsonl \
  --model my-model-v1 \
  --out eval_results/my-model-v1.json
```

---

## Repository Layout

```text
citation-needed/
├── .github/workflows/ci.yml        # Python 3.11/3.12 CI: ruff, pytest, validate-bench
├── AGENTS.md                       # Mission, linguistic invariants & guide for AI agents
├── LICENSE                         # MIT license for toolkit code
├── pyproject.toml                  # Hatchling build, extras, pytest & ruff config
├── docs/
│   ├── DATASET_CARD.md             # HF-format Dataset Card for bihung v2 (CC BY-SA 4.0)
│   └── LICENSING.md                # 3-tier open-license firewall
├── src/citation_needed/
│   ├── cli.py                      # 7-subcommand CLI entry point
│   ├── normalize/
│   │   ├── common.py               # NFC cleanup, script profiling, DTP mojibake detector
│   │   ├── assamese.py             # as normalization & Bengali-leakage purity guard
│   │   └── bodo.py                 # brx U+02BC apostrophe, script-mode, Hindi guard, slugs
│   ├── data/
│   │   ├── bihung.py               # Reproducible bihung -> JSONL/Parquet/SQLite pipeline
│   │   └── lexicon_schema.json     # Draft 2020-12 schema for cleaned lexicon entries
│   ├── audit/
│   │   └── token_tax.py            # tiktoken fertility/parity & batch corpus auditor
│   └── bench/
│       └── scorers.py              # brx-as-bench validator & EEE JSON scorer
├── tests/                          # Unit, edge-case, FTS5, Parquet, schema & CLI tests
├── benchmarks/brx-as-bench/        # Eval schema, draft fixtures & Inspect/lm-eval adapters
└── artifacts/lexicon/              # Git-ignored build outputs (rebuild via build-lexicon)
```

---

## Licensing Matrix

| Component | Path | License | Notes |
| --- | --- | --- | --- |
| Toolkit code, CLI, tests, CI | `src/`, `tests/`, `.github/` | **MIT** | Permissive; zero copyleft on software. |
| Derived `bihung` v2 lexicon | `artifacts/lexicon/*` | **CC BY-SA 4.0** | Upstream `bihung.org` + Bodo Sahitya Sabha attribution required; ShareAlike applies to derivatives. |
| Evaluation suite (`brx-as-bench`) | `benchmarks/brx-as-bench/` | **CC BY 4.0** | Permissive for academic and industry evaluation; attribution required. |

Full rules and boundaries are documented in [docs/LICENSING.md](docs/LICENSING.md).

---

## Verification

```bash
ruff check src tests benchmarks/brx-as-bench/adapters
pytest
citation-needed validate-bench --dir benchmarks/brx-as-bench
```

---

## Roadmap

1. **Core Toolkit *(shipped v0.1.0)*** — Zero-dependency `as`/`brx` normalization and purity guards, reproducible `bihung` v2 lexicon builder (`jsonl`/`parquet`/`sqlite` + `manifest.json`), `tiktoken` token-tax diagnostics, benchmark harness, CLI, and CI.
2. **Native-Verified `brx-as-bench`** — Replace `draft` fixtures with native-reviewed items across all 6 tracks (starting with direct `brx ↔ as` translation, Romanized input, code-mixing, Bodo morphology/tone, and Assam/BTR QA) and publish reproducible per-language model baselines.
3. **Additional Underrepresented Languages & Modalities** — Expand normalization, token-tax, and eval packs to neighboring Northeast India languages (`mni`, `lus`, `kha`, `grt`, `trp`, `nag`, `mjw`), plus lightweight morphology, offline transliteration, and ASR/OCR error-taxonomy scorers.
