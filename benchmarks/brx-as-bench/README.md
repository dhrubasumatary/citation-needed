# `brx-as-bench`

Open, script-purity-aware evaluation harness and schema specification for **Assamese (`as`)** and **Bodo (`brx`)** AI systems.

> **Status notice:** `data/seed_draft.jsonl` currently holds **12 unverified schema fixtures** (`"status": "draft"`). They validate the schema, normalizers, scorers, and adapters — **do not report scores on `seed_draft.jsonl` as native-verified benchmark results.**

---

## Tracks

All items conform to [`schema.json`](schema.json) (JSON Schema Draft 2020-12) and belong to one of six tracks:

| Track | Focus | Example Directions |
| --- | --- | --- |
| `script_purity` | Repairing Bengali `র` (`U+09B0`) → Assamese `ৰ` (`U+09F0`) without touching valid `ব` (`U+09AC`), and canonicalizing Bodo `'`/`’` → `ʼ` (`U+02BC`). | `as → as`, `brx → brx` |
| `roman_norm` | Normalizing informal Romanized typing (e.g., Bodo `w` for `/ɯ/`) into clean native script. | `brx-Latn → brx`, `as-Latn → as` |
| `brx_as_bridge` | Direct Bodo ↔ Assamese translation without pivoting through English. | `brx → as`, `as → brx` |
| `codemix` | Understanding and normalizing Assamese–English and Bodo–English code-mixed messages. | `mixed → en`, `mixed → brx` |
| `morphology_tone` | Noun classifiers, agreement, and authentic orthographic conventions across `as` and `brx`. | `en → as`, `en → brx` |
| `assam_btr_qa` | Concise regional factual QA grounded in Assam and the Bodoland Territorial Region (BTR). | `en → as`, `en → brx` |

---

## `draft` vs `native_verified`

Every item carries a required `status` field:

- **`draft`**: Author/contributor schema fixture or unreviewed candidate. Useful for harness testing, smoke checks, and annotation staging. **Never claim native gold sign-off.**
- **`native_verified`**: Reviewed and signed off by fluent native Assamese/Bodo speakers for linguistic naturalness, factual accuracy, script purity (`ৰ`/`ৱ`, `U+02BC`), and acceptable variants.

The scorer propagates `status_counts` and `benchmark.contains_draft_items` directly into every JSON report so downstream leaderboards and dashboards cannot accidentally mix draft smoke runs with verified evaluations.

---

## Scoring Methodology

`citation_needed.bench.scorers` computes fully deterministic, zero-LLM-judge per-item metrics:

- **`exact_match`**: `1.0` if normalized prediction matches the normalized `reference` or any entry in `accepted_variants` (using `normalize_assamese` for `as`, `normalize_bodo` for `brx`, and collapsed casefolded whitespace for `en`).
- **`substring_match`**: `1.0` if any normalized reference appears inside the normalized prediction. Serves as a deterministic floor that avoids the common 17–25 pp Indic spelling/wrapper penalty when models add brief conversational framing.
- **`chrf_pp`**: Sentence-level `chrF++` (`sacrebleu.sentence_chrf(..., word_order=2).score / 100.0`) across `[reference, *accepted_variants]`. Gracefully warns and emits `null` if `sacrebleu` is not installed.
- **`script_purity`**: Purity score in `[0.0, 1.0]` from `check_assamese_purity` (`as`) or `check_bodo_purity` (`brx`); `1.0` for `en` targets; `0.0` for empty `as`/`brx` predictions.
- **`bengali_ra_leakage`** (`as` targets only, `bool`): `true` when Bengali `র` (`U+09B0`) appears in the prediction.
- **`hindi_leakage`** (`brx` targets only, `bool`): `true` when multiple Hindi-only markers outnumber Bodo markers.
- **`apostrophe_canonical`** (`brx` targets when `U+02BC` appears in `reference`, `bool`): `true` iff canonical `ʼ` (`U+02BC`) is present and no variant apostrophes (`'`/`’`/etc.) are attached to Devanagari words.

---

## Every Eval Ever (EEE) Output Envelope

`score_predictions()` emits an EEE-compatible JSON object:

```json
{
  "schema_version": "0.1.0",
  "benchmark": {
    "name": "brx-as-bench",
    "version": "0.1.0-draft",
    "gold_file": "...",
    "total_items": 12,
    "status_counts": { "draft": 12 },
    "contains_draft_items": true
  },
  "model": {
    "name": "example-model",
    "predictions_file": "..."
  },
  "timestamp_utc": "2026-12-22T22:50:00+00:00",
  "metrics_meta": {
    "chrf_pp_available": true,
    "warnings": [],
    "missing_prediction_ids": [],
    "extra_prediction_ids": []
  },
  "summary": { "count": 12, "exact_match": 1.0, "substring_match": 1.0, "chrf_pp": 1.0, "script_purity": 1.0, "bengali_ra_leakage_rate": 0.0, "hindi_leakage_rate": 0.0, "apostrophe_canonical_rate": 1.0, "status_counts": { "draft": 12 } },
  "by_track": { "...": {} },
  "by_target_lang": { "...": {} },
  "items": [ "..." ]
}
```

---

## CLI Usage

```bash
# Validate all JSONL files against schema.json (Draft 2020-12) and check unique IDs
citation-needed validate-bench --dir benchmarks/brx-as-bench

# Score a predictions JSONL ({"id": "...", "prediction": "..."}) into EEE JSON
citation-needed score-bench \
  --gold benchmarks/brx-as-bench/data/seed_draft.jsonl \
  --preds path/to/preds.jsonl \
  --model my-model-name \
  --out artifacts/brx_as_report.json
```

## Adapters

- **Inspect AI**: [`adapters/inspect_ai_task.py`](adapters/inspect_ai_task.py) — lazily imports `inspect_ai` so the core toolkit runs without it installed.
- **EleutherAI `lm-eval-harness`**: [`adapters/lm_eval_brx_as_bench.yaml`](adapters/lm_eval_brx_as_bench.yaml) — points directly to `benchmarks/brx-as-bench/data/*.jsonl`.

---

## License

- Benchmark schema, data files, and fixtures in `benchmarks/brx-as-bench/` are licensed under **Creative Commons Attribution 4.0 International (`CC-BY-4.0`)**.
- Toolkit source code under `src/citation_needed/` is licensed under the repository **MIT** license.
