"""Command-line interface for citation-needed."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from citation_needed.audit import audit_corpus_lines, compare_token_tax, load_parallel_jsonl
from citation_needed.data import build_bihung_lexicon
from citation_needed.normalize import (
    check_assamese_purity,
    check_bodo_purity,
    normalize_assamese,
    normalize_bodo,
)


def _read_text_arg(text: str | None, file_path: str | None) -> str:
    if file_path:
        return Path(file_path).read_text(encoding="utf-8")
    if text is not None:
        return text
    return sys.stdin.read()


def _cmd_normalize(args: argparse.Namespace) -> int:
    raw = _read_text_arg(args.text, args.file)
    if args.lang == "as":
        out = normalize_assamese(raw, nukta_mode=args.nukta_mode)
    else:
        out = normalize_bodo(raw)
    sys.stdout.write(out + ("\n" if not out.endswith("\n") else ""))
    return 0


def _cmd_check_purity(args: argparse.Namespace) -> int:
    raw = _read_text_arg(args.text, args.file)
    report = check_assamese_purity(raw) if args.lang == "as" else check_bodo_purity(raw)
    print(json.dumps(asdict(report), indent=2, ensure_ascii=False))
    return 0 if report.purity_score >= args.min_score else 1


def _cmd_audit_corpus(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    with in_path.open(encoding="utf-8") as f:
        if in_path.suffix == ".jsonl":
            lines = (
                json.loads(line).get(args.field, "")
                for line in f
                if line.strip()
            )
            summary = audit_corpus_lines(lines, lang=args.lang)
        else:
            summary = audit_corpus_lines(f, lang=args.lang)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def _cmd_build_lexicon(args: argparse.Namespace) -> int:
    formats = tuple(p.strip() for p in args.formats.split(",") if p.strip())
    manifest, written = build_bihung_lexicon(
        Path(args.source_dir),
        Path(args.out_dir),
        formats=formats,
        validate=not args.no_validate,
    )
    out = {
        "manifest": asdict(manifest),
        "files": {k: str(v) for k, v in written.items()},
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def _cmd_token_tax(args: argparse.Namespace) -> int:
    rows = load_parallel_jsonl(Path(args.input))
    encs = tuple(e.strip() for e in args.encodings.split(",") if e.strip())
    langs = tuple(lg.strip() for lg in args.langs.split(",") if lg.strip())
    results = compare_token_tax(rows, encodings=encs, langs=langs)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_validate_bench(args: argparse.Namespace) -> int:
    from citation_needed.bench import validate_benchmark_dir

    summary = validate_benchmark_dir(Path(args.dir))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def _cmd_score_bench(args: argparse.Namespace) -> int:
    from citation_needed.bench import score_predictions

    result = score_predictions(
        gold_path=Path(args.gold),
        preds_path=Path(args.preds),
        model_name=args.model,
    )
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="citation-needed",
        description="Assamese (as) and Bodo (brx) AI foundation CLI.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_norm = sub.add_parser("normalize", help="Normalize Assamese or Bodo text.")
    p_norm.add_argument("--lang", choices=["as", "brx"], required=True)
    p_norm.add_argument("--nukta-mode", choices=["decomposed", "precomposed", "preserve"], default="decomposed")
    p_norm.add_argument("--file", help="Read input from UTF-8 file.")
    p_norm.add_argument("text", nargs="?", help="Inline text (defaults to stdin).")
    p_norm.set_defaults(func=_cmd_normalize)

    p_pur = sub.add_parser("check-purity", help="Audit a text sample for script/leakage issues.")
    p_pur.add_argument("--lang", choices=["as", "brx"], required=True)
    p_pur.add_argument("--min-score", type=float, default=0.0)
    p_pur.add_argument("--file", help="Read input from UTF-8 file.")
    p_pur.add_argument("text", nargs="?", help="Inline text (defaults to stdin).")
    p_pur.set_defaults(func=_cmd_check_purity)

    p_aud = sub.add_parser("audit-corpus", help="Audit a plain-text or JSONL corpus file.")
    p_aud.add_argument("--lang", choices=["as", "brx"], required=True)
    p_aud.add_argument("--input", required=True)
    p_aud.add_argument("--field", default="text", help="JSONL key to audit (default: text).")
    p_aud.set_defaults(func=_cmd_audit_corpus)

    p_lex = sub.add_parser("build-lexicon", help="Clean bihung data.json and export ML formats.")
    p_lex.add_argument("--source-dir", required=True)
    p_lex.add_argument("--out-dir", default="artifacts/lexicon")
    p_lex.add_argument("--formats", default="jsonl,parquet,sqlite")
    p_lex.add_argument("--no-validate", action="store_true")
    p_lex.set_defaults(func=_cmd_build_lexicon)

    p_tax = sub.add_parser("token-tax", help="Measure token fertility & EN parity on parallel JSONL.")
    p_tax.add_argument("--input", required=True)
    p_tax.add_argument("--encodings", default="cl100k_base,o200k_base")
    p_tax.add_argument("--langs", default="en,as,brx")
    p_tax.set_defaults(func=_cmd_token_tax)

    p_vb = sub.add_parser("validate-bench", help="Validate brx-as-bench JSONL files against schema.")
    p_vb.add_argument("--dir", default="benchmarks/brx-as-bench")
    p_vb.set_defaults(func=_cmd_validate_bench)

    p_sb = sub.add_parser("score-bench", help="Score predictions JSONL against gold items (EEE JSON).")
    p_sb.add_argument("--gold", required=True)
    p_sb.add_argument("--preds", required=True)
    p_sb.add_argument("--model", default="unknown")
    p_sb.add_argument("--out", help="Optional path to write JSON report.")
    p_sb.set_defaults(func=_cmd_score_bench)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
