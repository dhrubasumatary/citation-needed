"""Bodo (brx / brx_Deva) orthography canonicalization, script-mode detection, and purity guards.

Key Bodo-specific realities handled:
- Official apostrophe in Devanagari Bodo is `ʼ` (U+02BC, MODIFIER LETTER APOSTROPHE),
  explicitly documented in Unicode 16.0/17.0 Core Spec Ch. 12 (e.g., `बरʼ`).
  Real-world corpora (including raw `bihung/data.json`) mix ASCII `'` (U+0027) and
  curly `’` (U+2019), zeroing out exact-match lookup and fragmenting tokenizers.
- Real-world phone/social typing heavily uses unstandardized Romanized Bodo,
  characteristically using `w` as a vowel for /ɯ/ (`gwrwbtha`, `mwjang`, `kwrwi`).
- Sharing Devanagari with Hindi causes silent corpus contamination (e.g., Hindi
  sentences leaking into Bodo splits of `IndicCorpV2`).
- Complete letter → URL slug table covering all 41 dictionary headword initials
  (fixing the 5 letters missing in `bihungorg/bihung`: ओ, ऊ, ऐ, ठ, ढ).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from citation_needed.normalize.common import (
    clean_unicode,
    estimate_mojibake_score,
    script_profile,
)

BODO_APOSTROPHE = "\u02bc"  # ʼ MODIFIER LETTER APOSTROPHE
DANDA = "\u0964"  # ।

# Variant apostrophes commonly typed instead of U+02BC in Bodo Devanagari words
_VARIANT_APOSTROPHES = "'\u2019\u2018\u02bb`\u2032"
_VARIANT_APOS_CLASS = re.escape(_VARIANT_APOSTROPHES)

# Only rewrite a variant apostrophe when attached directly inside/at end of a
# Devanagari word (so `'क'` quoted tokens or English `don't` stay untouched!).
_DEVA_INTERNAL_APOS_RE = re.compile(rf"(?<=[\u0900-\u097F])[{_VARIANT_APOS_CLASS}](?=[\u0900-\u097F])")
_DEVA_TRAILING_APOS_RE = re.compile(
    rf"(?<=[\u0900-\u097F])[{_VARIANT_APOS_CLASS}](?=$|[\s,.;:!?।॥)\]])"
)
# Detect paired opening quote `'word'` so we don't turn its closing quote into U+02BC
_QUOTED_DEVA_SPAN_RE = re.compile(r"(['‘`])([\u0900-\u097F]+)(['’`])")

_PIPE_AS_DANDA_RE = re.compile(r"(?<=[\u0900-\u097F\u0966-\u096F])\s*\|\s*")
_DOUBLE_DANDA_ASCII_RE = re.compile(r"(?<=[\u0900-\u097F])\s*\|\|\s*")
_DEVA_WORD_RE = re.compile(r"[\u0900-\u097F\u02BC\u200C\u200D]+")

# High-frequency Hindi-only function words / verb forms indicating Hindi leakage into Bodo
_HINDI_ONLY_MARKERS = frozenset(
    {
        "हैं",
        "है",
        "था",
        "थी",
        "थे",
        "में",
        "नहीं",
        "और",
        "क्योंकि",
        "इसलिए",
        "होता",
        "होती",
        "होते",
        "किया",
        "किये",
        "गया",
        "गयी",
        "गये",
        "अपना",
        "अपने",
        "अपनी",
        "उनके",
        "उनका",
        "उनकी",
        "इसके",
        "इसका",
        "इसकी",
        "लेकिन",
        "करते",
        "करता",
        "करती",
    }
)

# High-frequency Bodo Devanagari markers (postpositions, auxiliaries, common nouns)
_BODO_DEVA_MARKERS = frozenset(
    {
        "आरो",
        "नाथाय",
        "मोन",
        "दों",
        "गोन",
        "थाखाय",
        "मानसि",
        "बिथां",
        "जादों",
        "जागोन",
        "फोर",
        "जाय",
        "माव",
        "गैया",
        "बरʼ",
        "बर",
        "अनथाइ",
        "गोसो",
        "मोजां",
    }
)

# Devanagari nukta consonants rare/absent in native Bodo orthography (Hindi/Urdu loans)
_HINDI_NUKTA_RE = re.compile(r"[\u0958-\u095F]|[\u0915-\u0939]\u093C")

# Romanized Bodo lexical & orthographic cues (distinctive `w`=/ɯ/ vowel usage)
_BODO_ROMAN_LEXICON = frozenset(
    {
        "mwjang",
        "gwrwbtha",
        "kwrwi",
        "gwiya",
        "onthai",
        "nwgwr",
        "bwrai",
        "boro",
        "bodo",
        "thabwinw",
        "jwng",
        "phwr",
        "fwr",
        "ni",
        "ao",
        "aw",
        "arw",
        "aro",
        "nathai",
        "thakhai",
        "dong",
        "dwin",
        "dwi",
        "bar",
        "mansi",
        "gwsw",
        "bitha",
        "gwswm",
        "bwrwi",
        "ang",
        "nwng",
        "bi",
        "jong",
        "mwn",
        "gwn",
        "jadwng",
        "jagon",
    }
)
# Distinctive Bodo Romanized orthography: `w` acting as a vowel between consonants
_BODO_W_VOWEL_RE = re.compile(r"[bcdfghjklmnpqrstvwxyz]w[bcdfghjklmnpqrstvz]", re.IGNORECASE)
_EN_COMMON_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "is",
        "are",
        "was",
        "were",
        "for",
        "that",
        "with",
        "this",
        "from",
        "have",
        "has",
        "not",
        "but",
        "what",
        "your",
        "you",
        "they",
        "will",
        "would",
        "about",
        "there",
        "their",
        "which",
    }
)

# Backwards-compatible complete Devanagari initial → URL slug mapping.
# Preserves every existing slug from bihungorg/bihung while adding the 5 missing
# letters (ओ, ऊ, ऐ, ठ, ढ) that silently dropped 37 dictionary entries.
BODO_LETTER_TO_SLUG: dict[str, str] = {
    "अ": "a",
    "आ": "aa",
    "इ": "i",
    "ई": "ii",
    "उ": "u",
    "ऊ": "uu",
    "ऋ": "ru",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "अं": "an",
    "क": "ka",
    "ख": "kha",
    "ग": "ga",
    "घ": "gha",
    "ङ": "nga",
    "च": "ca",
    "छ": "cha",
    "ज": "ja",
    "झ": "jha",
    "ञ": "nya",
    "ट": "tta",
    "ठ": "ttha",
    "ड": "dda",
    "ढ": "ddha",
    "ण": "nna",
    "त": "ta",
    "थ": "tha",
    "द": "da",
    "ध": "dha",
    "न": "na",
    "प": "pa",
    "फ": "pha",
    "ब": "ba",
    "भ": "bha",
    "म": "ma",
    "य": "ya",
    "र": "ra",
    "ल": "la",
    "व": "va",
    "श": "sha",
    "ष": "ssa",
    "स": "sa",
    "ह": "ha",
    "क्ष": "ksha",
    "ड़": "rra",
    "ढ़": "rrha",
}

ScriptMode = Literal[
    "devanagari", "romanized_bodo", "code_mixed", "latin_other", "empty", "other"
]


@dataclass(frozen=True, slots=True)
class BodoPurityReport:
    """Audit result for a Bodo text sample."""

    script_mode: ScriptMode
    canonical_apostrophe_count: int
    variant_apostrophe_count: int
    devanagari_chars: int
    bengali_assamese_chars: int
    latin_chars: int
    hindi_nukta_count: int
    hindi_marker_hits: tuple[str, ...]
    bodo_marker_hits: tuple[str, ...]
    roman_w_vowel_hits: int
    has_hindi_leakage: bool
    mojibake_score: float
    purity_score: float
    issues: tuple[str, ...] = field(default_factory=tuple)


def normalize_bodo(
    text: str,
    *,
    canonicalize_apostrophe: bool = True,
    fix_danda: bool = True,
    collapse_ws: bool = True,
) -> str:
    """Normalize Bodo Devanagari text to canonical Unicode (incl. U+02BC apostrophe).

    Leaves paired single quotes around Devanagari spans (e.g. `'क'`) intact and
    does NOT mutate English contractions inside code-mixed text.
    """
    s = clean_unicode(text, collapse_ws=collapse_ws)
    if not s:
        return ""

    if canonicalize_apostrophe:
        # Temporarily protect matched single-quoted spans like `'क'`
        protected: list[str] = []

        def _protect(m: re.Match[str]) -> str:
            idx = len(protected)
            protected.append(m.group(0))
            return f"\ue000{idx}\ue001"

        s = _QUOTED_DEVA_SPAN_RE.sub(_protect, s)
        s = _DEVA_INTERNAL_APOS_RE.sub(BODO_APOSTROPHE, s)
        s = _DEVA_TRAILING_APOS_RE.sub(BODO_APOSTROPHE, s)
        for idx, orig in enumerate(protected):
            s = s.replace(f"\ue000{idx}\ue001", orig)

    if fix_danda:
        s = _DOUBLE_DANDA_ASCII_RE.sub("\u0965", s)
        s = _PIPE_AS_DANDA_RE.sub(DANDA, s)
        if collapse_ws:
            s = re.sub(r"([।॥])([^\s\"'”’)\]}।॥])", r"\1 \2", s)

    return s


def _count_variant_deva_apostrophes(text: str) -> int:
    """Count non-canonical apostrophes attached to Devanagari words (ignoring `'क'`)."""
    stripped = _QUOTED_DEVA_SPAN_RE.sub(lambda m: m.group(2), text)
    return len(_DEVA_INTERNAL_APOS_RE.findall(stripped)) + len(
        _DEVA_TRAILING_APOS_RE.findall(stripped)
    )


def detect_bodo_script_mode(text: str) -> ScriptMode:
    """Classify a text sample as Devanagari, Romanized Bodo, code-mixed, or other."""
    if not text or not text.strip():
        return "empty"
    prof = script_profile(text)
    if prof.letter_chars == 0:
        return "other"

    deva_r = prof.devanagari_ratio
    latn_r = prof.latin_ratio

    if deva_r >= 0.70:
        return "devanagari"
    if deva_r >= 0.15 and latn_r >= 0.15:
        return "code_mixed"
    if latn_r >= 0.70:
        words = re.findall(r"[A-Za-z]+", text.lower())
        w_vowel_hits = len(_BODO_W_VOWEL_RE.findall(text))
        brx_hits = sum(1 for w in words if w in _BODO_ROMAN_LEXICON)
        en_hits = sum(1 for w in words if w in _EN_COMMON_STOPWORDS)
        if (w_vowel_hits >= 1 or brx_hits >= 2) and en_hits <= brx_hits + w_vowel_hits:
            return "romanized_bodo"
        if brx_hits >= 1 and en_hits == 0 and len(words) <= 3:
            return "romanized_bodo"
        return "latin_other"
    return "other"


def check_bodo_purity(text: str) -> BodoPurityReport:
    """Audit a Bodo sample for apostrophe drift, Hindi leakage, and script mixing."""
    prof = script_profile(text)
    mode = detect_bodo_script_mode(text)
    canon_apos = text.count(BODO_APOSTROPHE)
    var_apos = _count_variant_deva_apostrophes(text)
    hindi_nukta = len(_HINDI_NUKTA_RE.findall(text))
    w_vowel_hits = len(_BODO_W_VOWEL_RE.findall(text))

    deva_words = set(_DEVA_WORD_RE.findall(text))
    hindi_hits = tuple(sorted(deva_words & _HINDI_ONLY_MARKERS))
    bodo_hits = tuple(sorted(deva_words & _BODO_DEVA_MARKERS))

    # Hindi leakage heuristic: multiple Hindi-only markers outnumbering Bodo markers
    has_hindi_leakage = len(hindi_hits) >= 2 and len(hindi_hits) > len(bodo_hits)

    mojibake_score, mojibake_reasons = estimate_mojibake_score(text)

    issues: list[str] = []
    penalty = 0.0

    if var_apos > 0:
        penalty += min(0.25, 0.08 * var_apos)
        issues.append(f"non_canonical_bodo_apostrophes:{var_apos}")

    if has_hindi_leakage:
        penalty += min(0.65, 0.25 + 0.12 * len(hindi_hits))
        issues.append(f"hindi_lexical_leakage:{','.join(hindi_hits[:5])}")
    elif hindi_hits and not bodo_hits:
        penalty += 0.15
        issues.append(f"hindi_marker_warning:{','.join(hindi_hits[:5])}")

    if hindi_nukta > 0 and prof.devanagari > 0:
        penalty += min(0.15, 0.04 * hindi_nukta)
        issues.append(f"hindi_nukta_chars:{hindi_nukta}")

    if prof.bengali_assamese > 0 and prof.devanagari > 0:
        penalty += min(0.35, prof.bengali_assamese_ratio * 0.6)
        issues.append(f"bengali_assamese_script_contamination:{prof.bengali_assamese}")

    if mojibake_score >= 0.45:
        penalty += min(0.7, mojibake_score)
        issues.append("suspected_legacy_dtp_mojibake")
        issues.extend(mojibake_reasons)

    purity_score = max(0.0, round(1.0 - min(1.0, penalty), 4))

    return BodoPurityReport(
        script_mode=mode,
        canonical_apostrophe_count=canon_apos,
        variant_apostrophe_count=var_apos,
        devanagari_chars=prof.devanagari,
        bengali_assamese_chars=prof.bengali_assamese,
        latin_chars=prof.latin,
        hindi_nukta_count=hindi_nukta,
        hindi_marker_hits=hindi_hits,
        bodo_marker_hits=bodo_hits,
        roman_w_vowel_hits=w_vowel_hits,
        has_hindi_leakage=has_hindi_leakage,
        mojibake_score=mojibake_score,
        purity_score=purity_score,
        issues=tuple(issues),
    )


def bodo_letter_slug(word: str) -> str | None:
    """Resolve the Devanagari dictionary initial slug for a Bodo headword."""
    norm = unicodedata.normalize("NFC", (word or "").strip())
    if not norm:
        return None
    # Check multi-char keys first (e.g., अं, क्ष, ड़, ढ़)
    for key in ("क्ष", "ड़", "ढ़", "अं"):
        if norm.startswith(key):
            return BODO_LETTER_TO_SLUG[key]
    first = norm[0]
    return BODO_LETTER_TO_SLUG.get(first)
