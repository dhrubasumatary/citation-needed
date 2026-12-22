"""Unit tests for Unicode hygiene, Assamese, and Bodo normalization and purity guards."""

from __future__ import annotations

import pytest

from citation_needed.normalize import (
    ASSAMESE_RA,
    ASSAMESE_WA,
    BENGALI_BA,
    BENGALI_RA,
    BODO_APOSTROPHE,
    bodo_letter_slug,
    check_assamese_purity,
    check_bodo_purity,
    clean_unicode,
    detect_bodo_script_mode,
    estimate_mojibake_score,
    normalize_assamese,
    normalize_bodo,
)


class TestCleanUnicode:
    def test_empty_string(self) -> None:
        assert clean_unicode("") == ""

    def test_nfc_normalization(self) -> None:
        # Decomposed e + combining acute accent -> precomposed U+00E9
        assert clean_unicode("cafe\u0301") == "caf\u00e9"

    def test_strips_bom_zwsp_and_invisible_chars(self) -> None:
        raw = "\ufeffঅসম\u200bৰ\u00ad \u2060भाषा\u034f"
        assert clean_unicode(raw) == "অসমৰ भाषा"

    def test_preserves_word_internal_zwj_zwnj_and_strips_edge_joiners(self) -> None:
        internal_zwj = "ক\u200dৰ"
        internal_zwnj = "ক\u200cৰ"
        raw = f"\u200d{internal_zwj} {internal_zwnj}\u200c"
        assert clean_unicode(raw) == f"{internal_zwj} {internal_zwnj}"

    def test_collapses_whitespace_and_blank_lines(self) -> None:
        raw = "  line1 \t  word2 \r\n\n\n\n   line2\t\n"
        assert clean_unicode(raw) == "line1 word2\n\nline2"

    def test_collapse_ws_false_keeps_spacing(self) -> None:
        raw = "\ufefffoo   \tbar\u200b"
        assert clean_unicode(raw, collapse_ws=False) == "foo   \tbar"


class TestEstimateMojibakeScore:
    def test_flags_legacy_dtp_artifact(self) -> None:
        score, reasons = estimate_mojibake_score("{r]stana{drvalaIivaSaoYaroKaa")
        assert score >= 0.45
        assert any("legacy_dtp_symbols_in_words" in r for r in reasons)
        assert any("abnormal_midword_case_flips" in r for r in reasons)

    def test_passes_clean_assamese_bodo_and_english(self) -> None:
        samples = [
            "অসমৰ ৰাজধানী দিছপুৰ আৰু গুৱাহাটী এটা ডাঙৰ চহৰ।",
            f"बर{BODO_APOSTROPHE} राव आरो मानसि मोजां दं।",
            "Clean English text with normal punctuation, numbers 123, and https://example.com/a{b}.",
        ]
        for text in samples:
            score, reasons = estimate_mojibake_score(text)
            assert score == 0.0
            assert reasons == []

    def test_empty_and_whitespace(self) -> None:
        assert estimate_mojibake_score("") == (0.0, [])
        assert estimate_mojibake_score("   \n\t ") == (0.0, [])

    def test_flags_replacement_and_control_chars(self) -> None:
        score, reasons = estimate_mojibake_score("bad\ufffdtext\x07here")
        assert score > 0.0
        assert any("replacement_or_control_chars" in r for r in reasons)


class TestNormalizeAssamese:
    def test_empty_string(self) -> None:
        assert normalize_assamese("") == ""

    def test_rewrites_bengali_ra_to_assamese_ra(self) -> None:
        raw = f"অসম{BENGALI_RA} প{BENGALI_RA}া"
        expected = f"অসম{ASSAMESE_RA} প{ASSAMESE_RA}া"
        out = normalize_assamese(raw)
        assert out == expected
        assert BENGALI_RA not in out

    def test_can_disable_bengali_ra_rewrite(self) -> None:
        raw = f"অসম{BENGALI_RA}"
        assert normalize_assamese(raw, fix_bengali_ra=False) == raw

    def test_never_rewrites_ba_to_wa(self) -> None:
        # Both ব (U+09AC, /b/) and ৱ (U+09F1, /w/) are distinct and valid in Assamese.
        raw = f"বাবে আৰু ৱেব {BENGALI_BA}ৰ {ASSAMESE_WA}াই"
        out = normalize_assamese(raw)
        assert out.count(BENGALI_BA) == raw.count(BENGALI_BA)
        assert out.count(ASSAMESE_WA) == raw.count(ASSAMESE_WA)
        assert BENGALI_BA in out
        assert ASSAMESE_WA in out

    def test_nukta_modes(self) -> None:
        pre = "\u09df \u09dc \u09dd"  # য় ড় ঢ়
        dec = "\u09af\u09bc \u09a1\u09bc \u09a2\u09bc"  # য় ড় ঢ়
        mixed = "\u09df \u09a1\u09bc"

        assert normalize_assamese(pre, nukta_mode="decomposed") == dec
        assert normalize_assamese(dec, nukta_mode="precomposed") == pre
        # Precomposed Unicode composition exclusions (U+09DC/09DD/09DF) are
        # shielded across NFC when nukta_mode="preserve".
        assert normalize_assamese(mixed, nukta_mode="preserve") == mixed

        with pytest.raises(ValueError, match="Invalid nukta_mode"):
            normalize_assamese(pre, nukta_mode="unknown")  # type: ignore[arg-type]

    def test_ascii_pipe_to_danda(self) -> None:
        raw = "অসমীয়া ভাষা |আৰু সংস্কৃতি ||"
        out = normalize_assamese(raw)
        assert out == "অসমীয়া ভাষা। আৰু সংস্কৃতি॥"
        assert "|" not in out


class TestCheckAssamesePurity:
    def test_clean_assamese(self) -> None:
        text = "অসমৰ মানুহে অসমীয়া ভাষা কয় আৰু তেওঁলোকৰ বাবে এইটো গৌৰৱৰ বিষয়।"
        rep = check_assamese_purity(text)
        assert rep.purity_score == 1.0
        assert rep.bengali_ra_count == 0
        assert rep.assamese_ra_count > 0
        assert rep.assamese_wa_count > 0
        assert rep.bengali_ba_count > 0
        assert rep.has_bengali_leakage is False
        assert rep.suspected_legacy_dtp is False
        assert rep.mixed_nukta_styles is False
        assert rep.issues == ()

    def test_flags_bengali_ra_leakage(self) -> None:
        text = f"অসম{BENGALI_RA} মানুহ ব{BENGALI_RA} ভাল।"
        rep = check_assamese_purity(text)
        assert rep.bengali_ra_count == 2
        assert rep.has_bengali_leakage is True
        assert rep.purity_score < 1.0
        assert any(i.startswith("bengali_ra_detected:") for i in rep.issues)

    def test_flags_bengali_lexical_markers(self) -> None:
        # Uses Bengali-only words (without Bengali ra) to isolate lexical detection
        text = "আমি এই কাজটা করতে চাই এবং সাথে আমাদের নেই।"
        rep = check_assamese_purity(text)
        assert "করতে" in rep.bengali_marker_hits
        assert "এবং" in rep.bengali_marker_hits
        assert "নেই" in rep.bengali_marker_hits
        assert rep.has_bengali_leakage is True
        assert rep.purity_score < 1.0
        assert any(i.startswith("bengali_lexical_markers:") for i in rep.issues)

    def test_flags_mixed_nukta_styles(self) -> None:
        text = "অসম\u09f0 \u09df \u09af\u09bc"
        rep = check_assamese_purity(text)
        assert rep.mixed_nukta_styles is True
        assert "mixed_nukta_composition" in rep.issues
        assert rep.purity_score < 1.0

    def test_flags_devanagari_contamination(self) -> None:
        text = "অসমৰ ভাষা नमस्ते भारत।"
        rep = check_assamese_purity(text)
        assert rep.devanagari_chars > 0
        assert any(i.startswith("devanagari_script_contamination:") for i in rep.issues)
        assert rep.purity_score < 1.0

    def test_flags_legacy_dtp_mojibake(self) -> None:
        text = "{r]stana{drvalaIivaSaoYaroKaa"
        rep = check_assamese_purity(text)
        assert rep.suspected_legacy_dtp is True
        assert rep.mojibake_score >= 0.45
        assert "suspected_legacy_dtp_mojibake" in rep.issues
        assert rep.purity_score < 0.5

    def test_handles_empty_string(self) -> None:
        rep = check_assamese_purity("")
        assert rep.purity_score == 1.0
        assert rep.bengali_assamese_chars == 0
        assert rep.has_bengali_leakage is False
        assert rep.suspected_legacy_dtp is False
        assert rep.issues == ()


class TestNormalizeBodo:
    def test_empty_string(self) -> None:
        assert normalize_bodo("") == ""

    def test_canonicalizes_apostrophe_in_and_after_devanagari(self) -> None:
        assert normalize_bodo("बर'") == f"बर{BODO_APOSTROPHE}"
        assert normalize_bodo("अक्त'") == f"अक्त{BODO_APOSTROPHE}"
        assert normalize_bodo("बर’") == f"बर{BODO_APOSTROPHE}"
        assert normalize_bodo("अक्त’ आरो म'जां") == f"अक्त{BODO_APOSTROPHE} आरो म{BODO_APOSTROPHE}जां"

    def test_preserves_paired_single_quoted_devanagari(self) -> None:
        assert normalize_bodo("'क'") == "'क'"
        assert normalize_bodo("‘क’ आरो बर'") == f"‘क’ आरो बर{BODO_APOSTROPHE}"

    def test_preserves_english_contractions_in_code_mixed_text(self) -> None:
        raw = "I don't know बर' राव it's ok."
        expected = f"I don't know बर{BODO_APOSTROPHE} राव it's ok."
        assert normalize_bodo(raw) == expected

    def test_ascii_pipe_to_danda(self) -> None:
        assert normalize_bodo("बर' राव |मोजां ||") == f"बर{BODO_APOSTROPHE} राव। मोजां॥"


class TestDetectBodoScriptMode:
    def test_devanagari(self) -> None:
        assert detect_bodo_script_mode(f"बर{BODO_APOSTROPHE} राव आरो मानसि मोजां दं।") == "devanagari"

    def test_romanized_bodo(self) -> None:
        assert detect_bodo_script_mode("mwjang gwrwbtha kwrwi") == "romanized_bodo"

    def test_code_mixed(self) -> None:
        assert detect_bodo_script_mode("मानसि आरो computer science दं") == "code_mixed"

    def test_latin_other(self) -> None:
        assert detect_bodo_script_mode("The quick brown fox jumps over the lazy dog") == "latin_other"

    def test_empty_and_other(self) -> None:
        assert detect_bodo_script_mode("") == "empty"
        assert detect_bodo_script_mode("   \t\n") == "empty"
        assert detect_bodo_script_mode("12345 !!!") == "other"


class TestCheckBodoPurity:
    def test_clean_bodo_with_canonical_apostrophe(self) -> None:
        text = f"बर{BODO_APOSTROPHE} मानसि आरो गोसो मोजां दं।"
        rep = check_bodo_purity(text)
        assert rep.script_mode == "devanagari"
        assert rep.purity_score == 1.0
        assert rep.canonical_apostrophe_count == 1
        assert rep.variant_apostrophe_count == 0
        assert rep.has_hindi_leakage is False
        assert rep.issues == ()

    def test_flags_variant_apostrophe(self) -> None:
        text = "बर' मानसि अक्त’ दं"
        rep = check_bodo_purity(text)
        assert rep.variant_apostrophe_count == 2
        assert rep.purity_score < 1.0
        assert any(i.startswith("non_canonical_bodo_apostrophes:") for i in rep.issues)

    def test_flags_hindi_lexical_leakage(self) -> None:
        text = "यह भाषा बहुत महत्वपूर्ण है और लेकिन इसमें नहीं होता था।"
        rep = check_bodo_purity(text)
        assert rep.has_hindi_leakage is True
        assert "है" in rep.hindi_marker_hits
        assert "और" in rep.hindi_marker_hits
        assert rep.purity_score < 1.0
        assert any(i.startswith("hindi_lexical_leakage:") for i in rep.issues)

    def test_flags_hindi_nukta(self) -> None:
        text = "बर\u02bc फ़िल्म ज़माना"
        rep = check_bodo_purity(text)
        assert rep.hindi_nukta_count >= 2
        assert rep.purity_score < 1.0
        assert any(i.startswith("hindi_nukta_chars:") for i in rep.issues)

    def test_flags_bengali_assamese_contamination(self) -> None:
        text = "बर\u02bc मानसि অসমীয়া ভাষা"
        rep = check_bodo_purity(text)
        assert rep.bengali_assamese_chars > 0
        assert rep.purity_score < 1.0
        assert any(i.startswith("bengali_assamese_script_contamination:") for i in rep.issues)


class TestBodoLetterSlug:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            # All 5 previously dropped letters in bihungorg/bihung
            ("ओख्रा", "o"),
            ("ऊ", "uu"),
            ("ऐरावत", "ai"),
            ("ठग", "ttha"),
            ("ढोल", "ddha"),
            # Multi-char keys and base vowel
            ("क्षमा", "ksha"),
            ("अंक", "an"),
            ("अनथाइ", "a"),
            ("ड़", "rra"),
            ("ढ़", "rrha"),
            # Empty / unmapped
            ("", None),
            ("   ", None),
            ("english", None),
        ],
    )
    def test_slug_resolution(self, word: str, expected: str | None) -> None:
        assert bodo_letter_slug(word) == expected
