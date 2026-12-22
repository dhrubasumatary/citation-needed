"""Tests for brx-as-bench validation, deterministic scoring, EEE envelope, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from citation_needed.bench import score_item, score_predictions, validate_benchmark_dir
from citation_needed.cli import main

BENCH_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "brx-as-bench"
SEED_GOLD = BENCH_DIR / "data" / "seed_draft.jsonl"


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )
    return path


def test_validate_seed_benchmark_dir() -> None:
    pytest.importorskip("jsonschema")
    summary = validate_benchmark_dir(BENCH_DIR)
    assert summary["valid"] is True
    assert summary["total_items"] == 12
    assert summary["status_counts"] == {"draft": 12}
    assert set(summary["track_counts"].keys()) == {
        "script_purity",
        "roman_norm",
        "brx_as_bridge",
        "codemix",
        "morphology_tone",
        "assam_btr_qa",
    }


def test_validate_rejects_duplicate_ids_and_bad_schema(tmp_path: Path) -> None:
    pytest.importorskip("jsonschema")
    schema_dst = tmp_path / "schema.json"
    schema_dst.write_text((BENCH_DIR / "schema.json").read_text(encoding="utf-8"), encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    good = {
        "id": "dup-1",
        "track": "script_purity",
        "source_lang": "as",
        "target_lang": "as",
        "prompt": "p",
        "reference": "অসমীয়া ভাষা",
        "accepted_variants": [],
        "status": "draft",
        "license": "CC-BY-4.0",
        "notes": "fixture",
    }
    bad = {**good, "track": "invalid_track"}
    _write_jsonl(data_dir / "items.jsonl", [good, good, bad])

    with pytest.raises(ValueError) as exc:
        validate_benchmark_dir(tmp_path)
    msg = str(exc.value)
    assert "duplicate" in msg.lower()
    assert "invalid_track" in msg


def test_score_item_edge_cases() -> None:
    as_gold = {
        "id": "t-as",
        "track": "script_purity",
        "source_lang": "as",
        "target_lang": "as",
        "reference": "অসমীয়া ভাষা আমাৰ গৌৰৱ",
        "accepted_variants": [],
    }
    # Bengali ra leakage (র instead of ৰ)
    res_leak = score_item(as_gold, "অসমীয়া ভাষা আমার গৌরব")
    assert res_leak["metrics"]["bengali_ra_leakage"] is True
    assert res_leak["metrics"]["script_purity"] < 1.0

    # Wrapper text hits substring floor even when EM is 0
    res_wrap = score_item(as_gold, "Answer: অসমীয়া ভাষা আমাৰ গৌৰৱ.")
    assert res_wrap["metrics"]["exact_match"] == 0.0
    assert res_wrap["metrics"]["substring_match"] == 1.0

    # Bodo U+02BC apostrophe drift flagged while normalized EM still passes
    brx_gold = {
        "id": "t-brx",
        "track": "morphology_tone",
        "source_lang": "brx",
        "target_lang": "brx",
        "reference": "बरʼ हारिमु",
        "accepted_variants": [],
    }
    res_apos = score_item(brx_gold, "बर' हारिमु")
    assert res_apos["metrics"]["apostrophe_canonical"] is False
    assert res_apos["metrics"]["exact_match"] == 1.0

    # Hindi leakage detected on Bodo target
    res_hi = score_item(brx_gold, "यह एक अच्छा वाक्य है और इसमें हिंदी है")
    assert res_hi["metrics"]["hindi_leakage"] is True


def test_score_predictions_oracle_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gold_rows = [json.loads(line) for line in SEED_GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    preds = [{"id": r["id"], "prediction": r["reference"]} for r in gold_rows]
    preds_path = _write_jsonl(tmp_path / "preds.jsonl", preds)

    report = score_predictions(SEED_GOLD, preds_path, model_name="oracle")
    assert report["model"]["name"] == "oracle"
    assert report["benchmark"]["contains_draft_items"] is True
    assert report["summary"]["exact_match"] == 1.0
    assert report["summary"]["substring_match"] == 1.0
    assert report["summary"]["script_purity"] == 1.0
    assert report["summary"]["bengali_ra_leakage_rate"] == 0.0
    assert report["summary"]["hindi_leakage_rate"] == 0.0
    assert report["summary"]["apostrophe_canonical_rate"] == 1.0
    if report["summary"]["chrf_pp"] is not None:
        assert report["summary"]["chrf_pp"] == pytest.approx(1.0)

    # CLI validate-bench & score-bench
    rc = main(["validate-bench", "--dir", str(BENCH_DIR)])
    assert rc == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is True

    out_report = tmp_path / "report.json"
    rc = main(
        [
            "score-bench",
            "--gold",
            str(SEED_GOLD),
            "--preds",
            str(preds_path),
            "--model",
            "oracle",
            "--out",
            str(out_report),
        ]
    )
    assert rc == 0
    assert json.loads(out_report.read_text(encoding="utf-8"))["summary"]["exact_match"] == 1.0
