# AGENTS.md

Instructions for AI coding/research agents working inside `citation-needed`.

## Mission

Build clean, open, zero-bloat **foundational AI infrastructure for underrepresented Northeast India and low-resource Indic languages** — starting with **Assamese (`as` / `asm_Beng`)** and **Bodo (`brx` / `brx_Deva`)**, with architecture designed to expand cleanly to neighboring underrepresented languages (e.g., Manipuri/Meitei `mni`, Mizo `lus`, Khasi `kha`, Garo `grt`, Kokborok `trp`, Nagamese `nag`, Karbi `mjw`).

Focus strictly on **reusable primitives that outlive any single model generation**:
1. Script & orthography normalization + purity/leakage guards (zero mandatory heavy deps).
2. Reproducible, schema-validated open lexicon/corpus pipelines (`JSONL`, ZSTD `Parquet`, offline `SQLite FTS5`).
3. Honest, ungated, human-native evaluation benchmarks (`brx-as-bench` and future language packs) using deterministic floors + script-purity metrics + Every Eval Ever (EEE) JSON envelopes.
4. Empirical tokenizer-tax and error-taxonomy diagnostics.

Do **not** turn this repo into a bloated web app, chatbot wrapper, or static HTML dump.

## Non-Negotiable Technical Rules

1. **Assamese (`as`) script integrity:**
   - Rewrite Bengali `র` (`U+09B0`) → Assamese `ৰ` (`U+09F0`) only on known-Assamese text.
   - **Never** blindly rewrite `ব` (`U+09AC`) → `ৱ` (`U+09F1`): Assamese contrasts `/b/` and `/w/`.
   - Treat Unicode Composition Exclusions (`ড়` `U+09DC`, `ঢ়` `U+09DD`, `য়` `U+09DF`) explicitly (`decomposed`, `precomposed`, or `preserve` must actually preserve them across NFC).
2. **Bodo (`brx`) orthography integrity:**
   - Official apostrophe in Devanagari Bodo is `ʼ` (`U+02BC`, Unicode Core Spec Ch. 12, e.g., `बरʼ`). Canonicalize ASCII `'` / curly `’` only inside/at the end of Devanagari words — never break paired quotes (`'क'`) or English contractions.
   - Preserve distinct homographs/multi-sense dictionary entries. Only collapse **exact** duplicate `(word, source, bodo_glosses, english_glosses)` records.
   - Keep `word_raw` alongside canonical `word` for provenance.
3. **Evaluation honesty:**
   - **Never** mark synthetic or LLM-generated items as `"status": "native_verified"`. Use `"status": "draft"` until a fluent native speaker verifies the item.
   - Always report **per-language** and **per-track** scores alongside deterministic floors (`substring_match`, `script_purity`, `bengali_ra_leakage`, `hindi_leakage`, `apostrophe_canonical`).
4. **License firewall (see `docs/LICENSING.md`):**
   - `src/`, `tests/`, `.github/`, CLI, schemas → **MIT**
   - Derived `bihung` lexicon outputs (`artifacts/lexicon/*`, git-ignored) → **CC BY-SA 4.0** (attribute `bihung.org` + Bodo Sahitya Sabha). Do **not** copy `bihung` glosses into `brx-as-bench` or commit raw/generated lexicon dumps into git.
   - `benchmarks/brx-as-bench/` → **CC BY 4.0** (clean-room, ungated).
5. **Repo hygiene:**
   - Keep `.venv/`, `artifacts/`, `*.parquet`, `*.sqlite`, and eval outputs out of git.
   - Add tests for every normalizer edge case, pipeline transformation, and benchmark rule.

## Dev & Verification Commands

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[all,dev]"

ruff check src tests benchmarks/brx-as-bench/adapters
pytest -v
citation-needed validate-bench --dir benchmarks/brx-as-bench
```

Rebuild the cleaned Bodo–English lexicon locally from a checkout of `bihungorg/bihung`:

```bash
citation-needed build-lexicon \
  --source-dir /path/to/bihung \
  --out-dir artifacts/lexicon \
  --formats jsonl,parquet,sqlite
```

## Active Technical Frontiers

When advancing this repository, prioritize high-leverage open primitives in order:
1. **Native-verified `brx-as-bench`:** Replace/expand `draft` fixtures with native-reviewed items across all 6 tracks — especially direct `brx ↔ as` parallel translation, messy Romanized inputs, code-mixing, Bodo morphology/tone homographs, and Assam/BTR regional QA.
2. **Real baseline runs:** Wire runner scripts for open-weight & API models, evaluate via `citation-needed score-bench` (Inspect AI / `lm-eval-harness`), and publish reproducible per-language scorecards + token-tax tables.
3. **Morphology & transliteration:** Lightweight, offline-fast Bodo morphological analyzer/segmenter and KV-cached/compact Roman ↔ Devanagari transliteration (and Assamese `as-Latn` ↔ `as-Beng` back-transliteration).
4. **Scale to more underrepresented NE languages:** Add modular language packs following the same `normalize/<lang>.py` + purity-guard + benchmark-track pattern (`mni`, `lus`, `kha`, `grt`, `trp`, `nag`, `mjw`).
5. **Speech & OCR eval hooks:** Add standardized WER/CER + catastrophic-error-rate (`>50% CER`) + `ৰ`/`ৱ`/`U+02BC` script-fidelity evaluators for Assamese/Bodo ASR, TTS, and historical print OCR.
