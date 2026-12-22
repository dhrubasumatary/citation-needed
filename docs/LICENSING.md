# Licensing Boundaries

`citation-needed` maintains a strict **3-tier open-license firewall** so researchers, developers, and downstream labs can use the toolkit and benchmark cleanly without accidental ShareAlike taint or provenance ambiguity.

---

## License Matrix

| Tier | Asset | Location | License | Attribution Required | ShareAlike / Copyleft |
| --- | --- | --- | --- | --- | --- |
| **Tier 1** | Toolkit code, CLI, tests, CI, schemas | `src/`, `tests/`, `.github/` | **MIT** | Copyright notice ([`LICENSE`](../LICENSE)) | **No** |
| **Tier 2** | Derived `bihung` v2 lexicon | `artifacts/lexicon/*` *(git-ignored; rebuilt locally)* | **CC BY-SA 4.0** | **`bihung.org` + Bodo Sahitya Sabha** | **Yes (ShareAlike)** |
| **Tier 3** | Evaluation suite (`brx-as-bench`) | `benchmarks/brx-as-bench/` | **CC BY 4.0** | `citation-needed` / `brx-as-bench` contributors | **No** |

---

## Rules

1. **Code (`MIT`):** All code under `src/`, `tests/`, `.github/`, and JSON schemas are MIT licensed. Running `citation-needed build-lexicon` does **not** relicense upstream data — every output record explicitly retains `"license": "CC-BY-SA-4.0"`.
2. **Derived `bihung` lexicon (`CC BY-SA 4.0`):** Generated outputs (`bihung_brx_en.jsonl`, `bihung_brx_en.parquet`, `bihung_brx_en.sqlite`, `manifest.json`) are derived from `bihungorg/bihung` (`data.json`, `data-roman.json`), sourced from Bodo Sahitya Sabha publications. Keep `artifacts/` git-ignored and preserve attribution + ShareAlike obligations when redistributing derivatives.
3. **`brx-as-bench` (`CC BY 4.0`):** Keep benchmark items clean-room and independent of `bihung` glosses so academic and industry teams can run evaluations freely with simple attribution. Do **not** train on evaluation items.
4. **External datasets:** Any separately licensed or proprietary datasets built downstream should live in a separate repository with explicit provenance and must never mix `CC BY-SA 4.0` records into their lineage unless intended to inherit ShareAlike.

*This document summarizes repository licensing boundaries and is not legal advice.*
