"""Tests for corpus auditing, token-tax diagnostics, and CLI subcommands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from citation_needed.audit import (
    audit_corpus_lines,
    compare_token_tax,
    load_parallel_jsonl,
    measure_token_tax,
)
from citation_needed.cli import main
from citation_needed.normalize.assamese import BENGALI_RA
from citation_needed.normalize.bodo import BODO_APOSTROPHE


class TestAuditCorpusLines:
    def test_assamese_audit_summary(self) -> None:
        lines = [
            "অসমৰ মানুহে অসমীয়া ভাষা কয়।",
            f"অসম{BENGALI_RA} প{BENGALI_RA}া ভালো",
            "{r]stana{drvalaIivaSaoYaroKaa",
            "   ",  # blank line ignored
        ]
        summary = audit_corpus_lines(lines, lang="as")
        assert summary["lang"] == "as"
        assert summary["total_lines"] == 3
        assert summary["clean_lines"] == 1
        assert summary["clean_ratio"] == round(1 / 3, 4)
        assert summary["cross_lang_leakage_lines"] == 1
        assert summary["suspected_mojibake_lines"] == 1
        assert 0.0 < float(summary["avg_purity_score"]) < 1.0  # type: ignore[arg-type]
        issues = summary["issue_counts"]
        assert isinstance(issues, dict)
        assert issues["bengali_ra_detected"] == 1
        assert issues["suspected_legacy_dtp_mojibake"] == 1
        assert "script_modes" not in summary

    def test_bodo_audit_summary_with_script_modes(self) -> None:
        lines = [
            f"बर{BODO_APOSTROPHE} मानसि आरो मोजां दं।",
            "mwjang gwrwbtha kwrwi",
            "यह बहुत महत्वपूर्ण है और लेकिन इसमें नहीं होता था।",
            "{r]stana{drvalaIivaSaoYaroKaa",
            "The quick brown fox jumps over the lazy dog",
        ]
        summary = audit_corpus_lines(lines, lang="brx")
        assert summary["lang"] == "brx"
        assert summary["total_lines"] == 5
        assert summary["clean_lines"] == 3
        assert summary["clean_ratio"] == 0.6
        assert summary["cross_lang_leakage_lines"] == 1
        assert summary["suspected_mojibake_lines"] == 1
        modes = summary["script_modes"]
        assert modes == {
            "devanagari": 2,
            "latin_other": 2,
            "romanized_bodo": 1,
        }

    def test_empty_corpus(self) -> None:
        summary = audit_corpus_lines(["", "  "], lang="as")
        assert summary["total_lines"] == 0
        assert summary["clean_lines"] == 0
        assert summary["clean_ratio"] == 0.0
        assert summary["avg_purity_score"] == 0.0

    def test_invalid_lang_raises(self) -> None:
        with pytest.raises(ValueError, match="Unsupported lang"):
            audit_corpus_lines(["hello"], lang="hi")


class TestTokenTax:
    def test_measure_and_compare_token_tax(self) -> None:
        tiktoken = pytest.importorskip("tiktoken")
        # Guard against offline sandbox where encoding files cannot be downloaded
        try:
            tiktoken.get_encoding("cl100k_base")
            tiktoken.get_encoding("o200k_base")
        except Exception as exc:
            pytest.skip(f"tiktoken encodings unavailable in environment: {exc}")

        en = ["The weather in Guwahati is warm and pleasant today."]
        as_ = ["গুৱাহাটীৰ বতৰ আজি গৰম আৰু মনোৰম।"]
        brx = [f"गुवाहाटीनि बोथोरा दिनै गुदुं आरो मोजां दं{BODO_APOSTROPHE}।"]

        en_stats = measure_token_tax(en, lang="en", encoding_name="o200k_base")
        assert en_stats.encoding == "o200k_base"
        assert en_stats.lang == "en"
        assert en_stats.samples == 1
        assert en_stats.total_words == len(en[0].split())
        assert en_stats.total_utf8_bytes == len(en[0].encode("utf-8"))
        assert en_stats.total_tokens > 0
        assert en_stats.tokens_per_word > 0
        assert en_stats.tokens_per_kb > 0
        assert en_stats.bytes_per_token > 0
        assert en_stats.en_parity_ratio is None

        as_stats = measure_token_tax(
            as_,
            lang="as",
            encoding_name="o200k_base",
            english_baseline_tokens=en_stats.total_tokens,
        )
        assert as_stats.en_parity_ratio == round(as_stats.total_tokens / en_stats.total_tokens, 4)

        rows = [
            {"en": en[0], "as": as_[0], "brx": brx[0]},
            {"en": "Good morning.", "as": "", "brx": ""},
        ]
        compared = compare_token_tax(
            rows,
            encodings=("cl100k_base", "o200k_base"),
            langs=("en", "as", "brx"),
        )
        assert len(compared) == 6
        by_key = {(r["encoding"], r["lang"]): r for r in compared}
        assert by_key[("o200k_base", "en")]["en_parity_ratio"] is None
        assert by_key[("o200k_base", "en")]["samples"] == 2
        # Non-EN languages only pair against rows where both EN and target are non-empty
        assert by_key[("o200k_base", "as")]["samples"] == 1
        assert by_key[("o200k_base", "brx")]["samples"] == 1
        assert float(by_key[("cl100k_base", "as")]["en_parity_ratio"]) > 1.0  # type: ignore[arg-type]
        assert float(by_key[("cl100k_base", "brx")]["en_parity_ratio"]) > 1.0  # type: ignore[arg-type]

    def test_load_parallel_jsonl(self, tmp_path: Path) -> None:
        p = tmp_path / "parallel.jsonl"
        p.write_text(
            json.dumps({"en": "hello", "as": "নমস্কাৰ", "id": 1}, ensure_ascii=False)
            + "\n\n"
            + json.dumps({"en": "world", "brx": "मुलुग"}, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
        rows = load_parallel_jsonl(p)
        assert rows == [
            {"en": "hello", "as": "নমস্কাৰ"},
            {"en": "world", "brx": "मुलुग"},
        ]


class TestCLI:
    def test_normalize_subcommand_as_and_brx(self, capsys: pytest.CaptureFixture[str]) -> None:
        rc = main(["normalize", "--lang", "as", "--nukta-mode", "precomposed", f"অসম{BENGALI_RA} \u09af\u09bc"])
        assert rc == 0
        assert capsys.readouterr().out.strip() == "অসমৰ \u09df"

        rc = main(["normalize", "--lang", "brx", "बर' राव |"])
        assert rc == 0
        assert capsys.readouterr().out.strip() == f"बर{BODO_APOSTROPHE} राव।"

    def test_check_purity_subcommand_thresholds(self, capsys: pytest.CaptureFixture[str]) -> None:
        rc_ok = main(["check-purity", "--lang", "as", "--min-score", "0.9", "অসমৰ ভাষা অসমীয়া।"])
        assert rc_ok == 0
        payload_ok = json.loads(capsys.readouterr().out)
        assert payload_ok["purity_score"] == 1.0

        rc_fail = main(["check-purity", "--lang", "brx", "--min-score", "0.95", "बर' राव"])
        assert rc_fail == 1
        payload_fail = json.loads(capsys.readouterr().out)
        assert payload_fail["variant_apostrophe_count"] == 1

    def test_audit_corpus_txt_and_jsonl(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        txt_path = tmp_path / "sample.txt"
        txt_path.write_text(
            f"অসমৰ ভাষা।\nঅসম{BENGALI_RA} ভাষা।\n",
            encoding="utf-8",
        )
        rc = main(["audit-corpus", "--lang", "as", "--input", str(txt_path)])
        assert rc == 0
        summary_txt = json.loads(capsys.readouterr().out)
        assert summary_txt["total_lines"] == 2
        assert summary_txt["cross_lang_leakage_lines"] == 1

        jsonl_path = tmp_path / "sample.jsonl"
        jsonl_path.write_text(
            "\n".join(
                [
                    json.dumps({"body": f"बर{BODO_APOSTROPHE} राव।"}, ensure_ascii=False),
                    json.dumps({"body": "mwjang gwrwbtha kwrwi"}, ensure_ascii=False),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        rc = main(
            ["audit-corpus", "--lang", "brx", "--input", str(jsonl_path), "--field", "body"]
        )
        assert rc == 0
        summary_jsonl = json.loads(capsys.readouterr().out)
        assert summary_jsonl["total_lines"] == 2
        assert summary_jsonl["clean_lines"] == 2
        assert summary_jsonl["script_modes"] == {"devanagari": 1, "romanized_bodo": 1}

    def test_build_lexicon_subcommand(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        src_dir = tmp_path / "bihung_src"
        src_dir.mkdir()
        (src_dir / "data.json").write_text(
            json.dumps(
                {
                    "words": [
                        {
                            "id": "1",
                            "word": "बर'",
                            "s": "dictionary",
                            "b": ["बर' मानसि"],
                            "e": ["Bodo"],
                        },
                        {
                            "id": "2",
                            "word": "ओख्रा",
                            "s": "dictionary",
                            "b": ["ओख्रा"],
                            "e": ["sky"],
                        },
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        out_dir = tmp_path / "lex_out"
        rc = main(
            [
                "build-lexicon",
                "--source-dir",
                str(src_dir),
                "--out-dir",
                str(out_dir),
                "--formats",
                "jsonl,sqlite",
                "--no-validate",
            ]
        )
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["manifest"]["output_entries"] == 2
        assert payload["manifest"]["missing_upstream_letters_recovered"] == 1
        assert Path(payload["files"]["jsonl"]).exists()
        assert Path(payload["files"]["sqlite"]).exists()
        assert Path(payload["files"]["manifest"]).exists()
