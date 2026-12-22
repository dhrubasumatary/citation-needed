"""Tokenizer fertility, bytes/token, and English-parity tax diagnostics for as & brx."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from citation_needed.normalize import check_assamese_purity, check_bodo_purity


@dataclass(frozen=True, slots=True)
class TokenizerStats:
    """Empirical tokenization metrics for one language-tokenizer pair."""

    encoding: str
    lang: str
    samples: int
    total_words: int
    total_utf8_bytes: int
    total_tokens: int
    tokens_per_word: float
    tokens_per_kb: float
    bytes_per_token: float
    en_parity_ratio: float | None = None


def measure_token_tax(
    texts: Sequence[str],
    *,
    lang: str,
    encoding_name: str = "o200k_base",
    english_baseline_tokens: int | None = None,
) -> TokenizerStats:
    """Measure token fertility, bytes/token, and optional parity vs English baseline.

    Requires optional extra: `pip install "citation-needed[audit]"` (`tiktoken`).
    """
    import tiktoken

    enc = tiktoken.get_encoding(encoding_name)
    non_empty = [t for t in texts if t and t.strip()]
    total_words = sum(len(t.split()) for t in non_empty)
    total_bytes = sum(len(t.encode("utf-8")) for t in non_empty)
    total_tokens = sum(len(enc.encode(t)) for t in non_empty)

    tpw = (total_tokens / total_words) if total_words else 0.0
    tpkb = (total_tokens / (total_bytes / 1000.0)) if total_bytes else 0.0
    bpt = (total_bytes / total_tokens) if total_tokens else 0.0
    parity = (
        round(total_tokens / english_baseline_tokens, 4)
        if english_baseline_tokens and english_baseline_tokens > 0
        else None
    )
    return TokenizerStats(
        encoding=encoding_name,
        lang=lang,
        samples=len(non_empty),
        total_words=total_words,
        total_utf8_bytes=total_bytes,
        total_tokens=total_tokens,
        tokens_per_word=round(tpw, 4),
        tokens_per_kb=round(tpkb, 2),
        bytes_per_token=round(bpt, 4),
        en_parity_ratio=parity,
    )


def compare_token_tax(
    parallel_rows: Iterable[dict[str, str]],
    *,
    encodings: Sequence[str] = ("cl100k_base", "o200k_base"),
    langs: Sequence[str] = ("en", "as", "brx"),
) -> list[dict[str, object]]:
    """Compute aligned parity ratios across parallel {en, as, brx} rows."""
    rows = list(parallel_rows)
    results: list[dict[str, object]] = []
    for enc_name in encodings:
        en_texts = [r.get("en", "") for r in rows]
        en_stats = measure_token_tax(en_texts, lang="en", encoding_name=enc_name)
        results.append(asdict(en_stats))
        for lang in langs:
            if lang == "en":
                continue
            lang_texts = [r.get(lang, "") for r in rows]
            if not any(t.strip() for t in lang_texts):
                continue
            # Pairwise baseline only on rows where BOTH en and lang are non-empty
            paired_en = [r["en"] for r in rows if r.get("en", "").strip() and r.get(lang, "").strip()]
            paired_l = [r[lang] for r in rows if r.get("en", "").strip() and r.get(lang, "").strip()]
            import tiktoken

            enc = tiktoken.get_encoding(enc_name)
            en_toks = sum(len(enc.encode(t)) for t in paired_en)
            stats = measure_token_tax(
                paired_l,
                lang=lang,
                encoding_name=enc_name,
                english_baseline_tokens=en_toks or None,
            )
            results.append(asdict(stats))
    return results


def audit_corpus_lines(lines: Iterable[str], *, lang: str) -> dict[str, object]:
    """Run batch script-purity & contamination checks across a corpus iterable."""
    total = 0
    clean = 0
    issue_counts: dict[str, int] = {}
    purity_sum = 0.0
    leakage_count = 0
    mojibake_count = 0
    mode_counts: dict[str, int] = {}

    for line in lines:
        text = line.strip()
        if not text:
            continue
        total += 1
        if lang == "as":
            rep = check_assamese_purity(text)
            purity_sum += rep.purity_score
            if rep.has_bengali_leakage:
                leakage_count += 1
            if rep.suspected_legacy_dtp:
                mojibake_count += 1
            if not rep.issues:
                clean += 1
            for issue in rep.issues:
                key = issue.split(":", 1)[0]
                issue_counts[key] = issue_counts.get(key, 0) + 1
        elif lang == "brx":
            rep_b = check_bodo_purity(text)
            purity_sum += rep_b.purity_score
            mode_counts[rep_b.script_mode] = mode_counts.get(rep_b.script_mode, 0) + 1
            if rep_b.has_hindi_leakage:
                leakage_count += 1
            if rep_b.mojibake_score >= 0.45:
                mojibake_count += 1
            if not rep_b.issues:
                clean += 1
            for issue in rep_b.issues:
                key = issue.split(":", 1)[0]
                issue_counts[key] = issue_counts.get(key, 0) + 1
        else:
            raise ValueError(f"Unsupported lang: {lang!r} (expected 'as' or 'brx')")

    summary: dict[str, object] = {
        "lang": lang,
        "total_lines": total,
        "clean_lines": clean,
        "clean_ratio": round(clean / total, 4) if total else 0.0,
        "avg_purity_score": round(purity_sum / total, 4) if total else 0.0,
        "cross_lang_leakage_lines": leakage_count,
        "suspected_mojibake_lines": mojibake_count,
        "issue_counts": dict(sorted(issue_counts.items())),
    }
    if mode_counts:
        summary["script_modes"] = dict(sorted(mode_counts.items()))
    return summary


def load_parallel_jsonl(path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append({k: str(v) for k, v in obj.items() if isinstance(v, str)})
    return rows
