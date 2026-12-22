"""Validation and deterministic EEE-compatible scoring for brx-as-bench."""

from __future__ import annotations

import json
import re
import warnings
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from citation_needed.normalize import (
    BODO_APOSTROPHE,
    check_assamese_purity,
    check_bodo_purity,
    normalize_assamese,
    normalize_bodo,
)

BENCHMARK_NAME = "brx-as-bench"
EEE_SCHEMA_VERSION = "0.1.0"
TRACKS: tuple[str, ...] = (
    "script_purity",
    "roman_norm",
    "brx_as_bridge",
    "codemix",
    "morphology_tone",
    "assam_btr_qa",
)

_WS_RE = re.compile(r"\s+")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a UTF-8 JSONL file into a list of dict objects, validating JSON lines."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"JSONL file not found: {p}")

    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    with p.open(encoding="utf-8") as f:
        for line_no, raw in enumerate(f, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                errors.append(f"{p.name}:{line_no}: invalid JSON ({exc.msg})")
                continue
            if not isinstance(obj, dict):
                errors.append(f"{p.name}:{line_no}: expected JSON object, got {type(obj).__name__}")
                continue
            rows.append(obj)

    if errors:
        raise ValueError("Invalid JSONL:\n" + "\n".join(errors))
    return rows


def validate_benchmark_dir(bench_dir: Path) -> dict[str, object]:
    """Validate all JSONL files in ``bench_dir/data`` against ``bench_dir/schema.json``.

    Uses ``jsonschema.Draft202012Validator`` and enforces unique item IDs across
    every JSONL file under ``bench_dir/data``.
    """
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise RuntimeError(
            "jsonschema is required for validate_benchmark_dir. "
            "Install with: pip install 'citation-needed[bench]'"
        ) from exc

    root = Path(bench_dir)
    schema_path = root / "schema.json"
    data_dir = root / "data"

    if not schema_path.is_file():
        raise ValueError(f"Missing schema file: {schema_path}")
    if not data_dir.is_dir():
        raise ValueError(f"Missing data directory: {data_dir}")

    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{schema_path}: invalid schema JSON ({exc.msg})") from exc

    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    jsonl_files = sorted(data_dir.glob("*.jsonl"))
    if not jsonl_files:
        raise ValueError(f"No *.jsonl files found under {data_dir}")

    errors: list[str] = []
    seen_ids: dict[str, str] = {}
    track_counts: Counter[str] = Counter()
    lang_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    total_items = 0

    for file_path in jsonl_files:
        rel = file_path.relative_to(root)
        with file_path.open(encoding="utf-8") as f:
            for line_no, raw in enumerate(f, start=1):
                stripped = raw.strip()
                if not stripped:
                    continue
                try:
                    item = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    errors.append(f"{rel}:{line_no}: invalid JSON ({exc.msg})")
                    continue

                if not isinstance(item, dict):
                    errors.append(
                        f"{rel}:{line_no}: expected JSON object, got {type(item).__name__}"
                    )
                    continue

                item_errors = sorted(validator.iter_errors(item), key=lambda e: list(e.path))
                if item_errors:
                    for err in item_errors:
                        loc = ".".join(str(p) for p in err.absolute_path) or "<root>"
                        errors.append(f"{rel}:{line_no}: [{loc}] {err.message}")

                item_id = item.get("id")
                if isinstance(item_id, str) and item_id:
                    location = f"{rel}:{line_no}"
                    if item_id in seen_ids:
                        errors.append(
                            f"{location}: duplicate id {item_id!r} (first seen at {seen_ids[item_id]})"
                        )
                    else:
                        seen_ids[item_id] = location

                total_items += 1
                if isinstance(item.get("track"), str):
                    track_counts[item["track"]] += 1
                if isinstance(item.get("target_lang"), str):
                    lang_counts[item["target_lang"]] += 1
                if isinstance(item.get("status"), str):
                    status_counts[item["status"]] += 1

    if errors:
        raise ValueError(
            f"Benchmark validation failed with {len(errors)} error(s):\n" + "\n".join(errors)
        )

    return {
        "dir": str(root),
        "files_checked": len(jsonl_files),
        "total_items": total_items,
        "track_counts": dict(sorted(track_counts.items())),
        "lang_counts": dict(sorted(lang_counts.items())),
        "status_counts": dict(sorted(status_counts.items())),
        "valid": True,
    }


def _normalize_for_match(text: str, target_lang: str) -> str:
    """Normalize text for deterministic exact/substring matching."""
    if not text:
        return ""
    if target_lang == "as":
        norm = normalize_assamese(text)
    elif target_lang == "brx":
        norm = normalize_bodo(text)
    else:
        norm = _WS_RE.sub(" ", text).strip()
    return _WS_RE.sub(" ", norm).strip().casefold()


def _dedupe_refs(reference: str, accepted_variants: list[str] | None) -> list[str]:
    """Build an ordered, deduplicated list of non-empty reference strings."""
    refs: list[str] = []
    seen: set[str] = set()
    for cand in [reference, *(accepted_variants or [])]:
        s = str(cand).strip()
        if s and s not in seen:
            seen.add(s)
            refs.append(s)
    return refs


def _import_sacrebleu() -> Any | None:
    try:
        import sacrebleu
    except ImportError:
        return None
    return sacrebleu


def _compute_chrf_pp(prediction: str, references: list[str], sacrebleu_mod: Any | None) -> float | None:
    """Compute sentence-level chrF++ (word_order=2) scaled to [0.0, 1.0]."""
    if sacrebleu_mod is None or not references:
        return None
    pred = prediction.strip()
    if not pred:
        return 0.0
    score = sacrebleu_mod.sentence_chrf(pred, references, word_order=2).score
    return round(float(score) / 100.0, 4)


def score_item(
    gold: dict[str, Any],
    prediction: str,
    *,
    sacrebleu_mod: Any | None = None,
    _resolve_sacrebleu: bool = True,
) -> dict[str, Any]:
    """Score a single prediction against a brx-as-bench gold item."""
    if sacrebleu_mod is None and _resolve_sacrebleu:
        sacrebleu_mod = _import_sacrebleu()
        if sacrebleu_mod is None:
            warnings.warn(
                "sacrebleu is not installed; chrf_pp will be reported as null. "
                "Install with: pip install 'citation-needed[bench]'",
                RuntimeWarning,
                stacklevel=2,
            )

    item_id = str(gold["id"])
    track = str(gold.get("track", "unknown"))
    source_lang = str(gold.get("source_lang", "unknown"))
    target_lang = str(gold.get("target_lang", "en"))
    status = str(gold.get("status", "draft"))
    reference = str(gold.get("reference", ""))
    accepted = [str(v) for v in (gold.get("accepted_variants") or [])]

    raw_pred = prediction if isinstance(prediction, str) else str(prediction)
    all_refs = _dedupe_refs(reference, accepted)

    pred_norm = _normalize_for_match(raw_pred, target_lang)
    ref_norms = [_normalize_for_match(r, target_lang) for r in all_refs]
    ref_norms = [r for r in ref_norms if r]

    exact_match = 1.0 if (pred_norm in ref_norms and bool(ref_norms)) else 0.0
    substring_match = (
        1.0 if (bool(pred_norm) and any(r in pred_norm for r in ref_norms)) else 0.0
    )
    chrf_pp = _compute_chrf_pp(raw_pred, all_refs, sacrebleu_mod)

    bengali_ra_leakage: bool | None = None
    hindi_leakage: bool | None = None
    apostrophe_canonical: bool | None = None
    purity_issues: list[str] = []

    if target_lang == "as":
        if not raw_pred.strip():
            script_purity = 0.0
            bengali_ra_leakage = False
            purity_issues.append("empty_prediction")
        else:
            report = check_assamese_purity(raw_pred)
            script_purity = float(report.purity_score)
            bengali_ra_leakage = report.bengali_ra_count > 0
            purity_issues = list(report.issues)
    elif target_lang == "brx":
        expects_apostrophe = BODO_APOSTROPHE in reference
        if not raw_pred.strip():
            script_purity = 0.0
            hindi_leakage = False
            if expects_apostrophe:
                apostrophe_canonical = False
            purity_issues.append("empty_prediction")
        else:
            report = check_bodo_purity(raw_pred)
            script_purity = float(report.purity_score)
            hindi_leakage = bool(report.has_hindi_leakage)
            if expects_apostrophe:
                apostrophe_canonical = (
                    report.canonical_apostrophe_count > 0
                    and report.variant_apostrophe_count == 0
                )
            purity_issues = list(report.issues)
    else:
        script_purity = 1.0

    return {
        "id": item_id,
        "track": track,
        "source_lang": source_lang,
        "target_lang": target_lang,
        "status": status,
        "reference": reference,
        "prediction": raw_pred,
        "metrics": {
            "exact_match": exact_match,
            "substring_match": substring_match,
            "chrf_pp": chrf_pp,
            "script_purity": script_purity,
            "bengali_ra_leakage": bengali_ra_leakage,
            "hindi_leakage": hindi_leakage,
            "apostrophe_canonical": apostrophe_canonical,
        },
        "purity_issues": purity_issues,
    }


def _mean_float(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _mean_bool(values: list[bool]) -> float | None:
    if not values:
        return None
    return round(sum(1.0 for v in values if v) / len(values), 4)


def _aggregate_items(items: list[dict[str, Any]]) -> dict[str, object]:
    exact_vals = [float(it["metrics"]["exact_match"]) for it in items]
    sub_vals = [float(it["metrics"]["substring_match"]) for it in items]
    chrf_vals = [
        float(it["metrics"]["chrf_pp"])
        for it in items
        if it["metrics"]["chrf_pp"] is not None
    ]
    purity_vals = [float(it["metrics"]["script_purity"]) for it in items]
    beng_vals = [
        bool(it["metrics"]["bengali_ra_leakage"])
        for it in items
        if it["metrics"]["bengali_ra_leakage"] is not None
    ]
    hindi_vals = [
        bool(it["metrics"]["hindi_leakage"])
        for it in items
        if it["metrics"]["hindi_leakage"] is not None
    ]
    apos_vals = [
        bool(it["metrics"]["apostrophe_canonical"])
        for it in items
        if it["metrics"]["apostrophe_canonical"] is not None
    ]
    status_counts = Counter(str(it.get("status", "draft")) for it in items)

    return {
        "count": len(items),
        "exact_match": _mean_float(exact_vals),
        "substring_match": _mean_float(sub_vals),
        "chrf_pp": _mean_float(chrf_vals),
        "script_purity": _mean_float(purity_vals),
        "bengali_ra_leakage_rate": _mean_bool(beng_vals),
        "hindi_leakage_rate": _mean_bool(hindi_vals),
        "apostrophe_canonical_rate": _mean_bool(apos_vals),
        "status_counts": dict(sorted(status_counts.items())),
    }


def score_predictions(
    gold_path: Path,
    preds_path: Path,
    model_name: str = "unknown",
) -> dict[str, object]:
    """Join gold and prediction JSONL files by ``id`` and return an EEE JSON report."""
    gold_file = Path(gold_path)
    preds_file = Path(preds_path)

    gold_rows = load_jsonl(gold_file)
    pred_rows = load_jsonl(preds_file)

    gold_by_id: dict[str, dict[str, Any]] = {}
    for row in gold_rows:
        item_id = row.get("id")
        if not isinstance(item_id, str) or not item_id:
            raise ValueError(f"{gold_file.name}: gold row missing non-empty string 'id'")
        if item_id in gold_by_id:
            raise ValueError(f"{gold_file.name}: duplicate gold id {item_id!r}")
        gold_by_id[item_id] = row

    preds_by_id: dict[str, str] = {}
    for row in pred_rows:
        item_id = row.get("id")
        if not isinstance(item_id, str) or not item_id:
            raise ValueError(f"{preds_file.name}: prediction row missing non-empty string 'id'")
        if "prediction" not in row:
            raise ValueError(f"{preds_file.name}: prediction row {item_id!r} missing 'prediction'")
        if item_id in preds_by_id:
            raise ValueError(f"{preds_file.name}: duplicate prediction id {item_id!r}")
        pred_val = row["prediction"]
        preds_by_id[item_id] = "" if pred_val is None else str(pred_val)

    sacrebleu_mod = _import_sacrebleu()
    runtime_warnings: list[str] = []
    if sacrebleu_mod is None:
        msg = (
            "sacrebleu is not installed; chrf_pp metrics are reported as null. "
            "Install with: pip install 'citation-needed[bench]'"
        )
        warnings.warn(msg, RuntimeWarning, stacklevel=2)
        runtime_warnings.append(msg)

    scored_items: list[dict[str, Any]] = []
    missing_ids: list[str] = []
    by_track: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_target_lang: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for item_id, gold in gold_by_id.items():
        missing = item_id not in preds_by_id
        if missing:
            missing_ids.append(item_id)
        pred_text = preds_by_id.get(item_id, "")
        scored = score_item(
            gold,
            pred_text,
            sacrebleu_mod=sacrebleu_mod,
            _resolve_sacrebleu=False,
        )
        scored["missing_prediction"] = missing
        scored_items.append(scored)
        by_track[scored["track"]].append(scored)
        by_target_lang[scored["target_lang"]].append(scored)

    extra_pred_ids = sorted(set(preds_by_id) - set(gold_by_id))
    overall_status_counts = Counter(str(it["status"]) for it in scored_items)

    return {
        "schema_version": EEE_SCHEMA_VERSION,
        "benchmark": {
            "name": BENCHMARK_NAME,
            "version": "0.1.0-draft",
            "gold_file": str(gold_file),
            "total_items": len(scored_items),
            "status_counts": dict(sorted(overall_status_counts.items())),
            "contains_draft_items": overall_status_counts.get("draft", 0) > 0,
        },
        "model": {
            "name": model_name,
            "predictions_file": str(preds_file),
        },
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "metrics_meta": {
            "chrf_pp_available": sacrebleu_mod is not None,
            "warnings": runtime_warnings,
            "missing_prediction_ids": missing_ids,
            "extra_prediction_ids": extra_pred_ids,
        },
        "summary": _aggregate_items(scored_items),
        "by_track": {
            track: _aggregate_items(rows) for track, rows in sorted(by_track.items())
        },
        "by_target_lang": {
            lang: _aggregate_items(rows) for lang, rows in sorted(by_target_lang.items())
        },
        "items": scored_items,
    }
