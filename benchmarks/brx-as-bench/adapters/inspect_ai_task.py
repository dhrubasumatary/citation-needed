"""Inspect AI adapter stub for brx-as-bench.

Imports ``inspect_ai`` lazily so the repository has zero hard dependency on it.
Install Inspect AI with ``pip install inspect-ai`` and run, for example:

    inspect eval benchmarks/brx-as-bench/adapters/inspect_ai_task.py \
        --model openai/gpt-4o-mini
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from citation_needed.bench.scorers import load_jsonl, score_item

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_brx_as_records(
    data_dir: Path | str | None = None,
    *,
    tracks: list[str] | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """Load brx-as-bench JSONL records without requiring ``inspect_ai``."""
    root = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    track_filter = set(tracks) if tracks else None
    records: list[dict[str, Any]] = []
    for jsonl_path in sorted(root.glob("*.jsonl")):
        for row in load_jsonl(jsonl_path):
            if track_filter is not None and row.get("track") not in track_filter:
                continue
            if status is not None and row.get("status") != status:
                continue
            records.append(row)
    return records


def build_brx_as_scorer() -> Any:
    """Return an Inspect AI scorer backed by ``citation_needed.bench.scorers``."""
    try:
        from inspect_ai.scorer import Score, mean, scorer
    except ImportError as exc:
        raise ImportError(
            "inspect-ai is required to build the Inspect scorer. "
            "Install with: pip install inspect-ai"
        ) from exc

    @scorer(metrics=[mean()])
    def brx_as_scorer() -> Any:
        async def _score(state: Any, target: Any) -> Score:
            gold = dict(state.metadata or {})
            gold.setdefault("id", str(state.sample_id))
            gold.setdefault("reference", target.text if hasattr(target, "text") else str(target))
            prediction = state.output.completion if state.output is not None else ""
            result = score_item(gold, prediction)
            metrics = result["metrics"]
            primary = (
                metrics["chrf_pp"]
                if metrics["chrf_pp"] is not None
                else metrics["substring_match"]
            )
            return Score(
                value=float(primary),
                answer=prediction,
                explanation=(
                    f"track={result['track']} target_lang={result['target_lang']} "
                    f"purity={metrics['script_purity']} "
                    f"exact={metrics['exact_match']} sub={metrics['substring_match']}"
                ),
                metadata=result,
            )

        return _score()

    return brx_as_scorer


def brx_as_bench(
    tracks: list[str] | None = None,
    status: str | None = None,
    data_dir: str | None = None,
) -> Any:
    """Construct an Inspect AI ``Task`` for brx-as-bench."""
    try:
        from inspect_ai import Task
        from inspect_ai.dataset import MemoryDataset, Sample
        from inspect_ai.solver import generate
    except ImportError as exc:
        raise ImportError(
            "inspect-ai is required to instantiate the brx_as_bench Task. "
            "Install with: pip install inspect-ai"
        ) from exc

    records = load_brx_as_records(data_dir, tracks=tracks, status=status)
    samples = [
        Sample(
            id=str(row["id"]),
            input=str(row["prompt"]),
            target=str(row["reference"]),
            metadata=row,
        )
        for row in records
    ]
    return Task(
        dataset=MemoryDataset(samples=samples, name="brx-as-bench"),
        solver=[generate()],
        scorer=build_brx_as_scorer()(),
        metadata={
            "benchmark": "brx-as-bench",
            "license": "CC-BY-4.0",
            "status_filter": status or "all",
            "tracks": tracks or "all",
        },
    )


__all__ = [
    "DEFAULT_DATA_DIR",
    "brx_as_bench",
    "build_brx_as_scorer",
    "load_brx_as_records",
]
