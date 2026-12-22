"""Assamese (as / asm_Beng) normalization and Bengali-leakage purity guards.

Key Unicode distinctions inside block U+0980..U+09FF (Eastern Nagari):
- Assamese RA: `ৰ` (U+09F0) vs Bengali RA: `র` (U+09B0).
  In clean Assamese orthography, `র` (U+09B0) must NEVER appear.
- Assamese WA: `ৱ` (U+09F1) vs Bengali BA: `ব` (U+09AC).
  Assamese legitimately uses BOTH `ব` (/b/) and `ৱ` (/w/), so `ব` is NEVER
  blindly rewritten to `ৱ`.
- Nukta letters (`য়` U+09DF, `ড়` U+09DC, `ঢ়` U+09DD) are excluded from Unicode
  NFC composition and therefore decompose under NFC to base + U+09BC. We support
  explicit `"decomposed"` (NFC-canonical, default) or `"precomposed"` output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from citation_needed.normalize.common import (
    clean_unicode,
    estimate_mojibake_score,
    script_profile,
)

ASSAMESE_RA = "\u09f0"  # ৰ
BENGALI_RA = "\u09b0"  # র
ASSAMESE_WA = "\u09f1"  # ৱ
BENGALI_BA = "\u09ac"  # ব
DANDA = "\u0964"  # ।

# Precomposed ↔ decomposed pairs (Unicode composition exclusions)
_NUKTA_PRE_TO_DEC = {
    "\u09dc": "\u09a1\u09bc",  # ড় → ড়
    "\u09dd": "\u09a2\u09bc",  # ঢ় → ঢ়
    "\u09df": "\u09af\u09bc",  # য় → য়
}
_NUKTA_DEC_TO_PRE = {v: k for k, v in _NUKTA_PRE_TO_DEC.items()}

# High-precision Bengali-only lexical markers (never standard Assamese)
_BENGALI_ONLY_WORDS = frozenset(
    {
        "করতে",
        "করে",
        "হয়",
        "হয়েছে",
        "হবে",
        "আছে",
        "নেই",
        "নয়",
        "এবং",
        "কিন্তু",
        "যে",
        "এই",
        "থেকে",
        "জন্য",
        "সাথে",
        "আমাদের",
        "তোমার",
        "তার",
        "তাদের",
        "হচ্ছে",
        "করছে",
        "বলে",
        "বলল",
        "গিয়ে",
        "যাবে",
    }
)

# High-precision Assamese-distinct lexical markers
_ASSAMESE_ONLY_WORDS = frozenset(
    {
        "আছে",  # shared with Bengali — deliberately excluded below
        "হৈছে",
        "নাই",
        "নহয়",
        "আৰু",
        "কিন্তু",  # shared
        "তেওঁ",
        "তেখেত",
        "তেওঁলোক",
        "আমাৰ",
        "তোমাৰ",
        "মোৰ",
        "আপোনাৰ",
        "কৰি",
        "কৰা",
        "কৰিব",
        "হ'ব",
        "হ’ব",
        "গ'ল",
        "গ’ল",
        "যাব",
        "পাৰে",
        "বাবে",
        "সৈতে",
        "পৰা",
        "থকা",
        "দিয়া",
        "দিয়া",
        "হয়",  # shared
        "হয়",
        "অসম",
        "অসমীয়া",
        "অসমীয়া",
    }
) - {"আছে", "কিন্তু", "হয়", "হয়"}

# Replace ASCII pipe used as danda when adjacent to Indic characters
_PIPE_AS_DANDA_RE = re.compile(r"(?<=[\u0980-\u09FF\u0900-\u097F\u09E6-\u09EF])\s*\|\s*")
_WORD_SPLIT_RE = re.compile(r"[^\u0980-\u09FF\u200C\u200D'’]+")
# Check Bengali vs Assamese `ত` + nukta or stray Devanagari danda (handled cleanly)
_DOUBLE_DANDA_ASCII_RE = re.compile(r"(?<=[\u0980-\u09FF])\s*\|\|\s*")


@dataclass(frozen=True, slots=True)
class AssamesePurityReport:
    """Audit result for an Assamese text sample."""

    bengali_ra_count: int
    assamese_ra_count: int
    assamese_wa_count: int
    bengali_ba_count: int
    devanagari_chars: int
    bengali_assamese_chars: int
    latin_chars: int
    mixed_nukta_styles: bool
    mojibake_score: float
    bengali_marker_hits: tuple[str, ...]
    assamese_marker_hits: tuple[str, ...]
    has_bengali_leakage: bool
    suspected_legacy_dtp: bool
    purity_score: float
    issues: tuple[str, ...] = field(default_factory=tuple)


def normalize_assamese(
    text: str,
    *,
    fix_bengali_ra: bool = True,
    fix_danda: bool = True,
    nukta_mode: Literal["decomposed", "precomposed", "preserve"] = "decomposed",
    collapse_ws: bool = True,
) -> str:
    """Normalize Assamese text to clean, canonical Unicode.

    Note: `ব` (U+09AC) is intentionally NOT rewritten to `ৱ` (U+09F1) because
    Assamese contrasts /b/ (`ব`) and /w/ (`ৱ`). Only `র` (U+09B0) → `ৰ` (U+09F0)
    is unambiguously safe for known-Assamese text.
    """
    if nukta_mode not in ("decomposed", "precomposed", "preserve"):
        raise ValueError(f"Invalid nukta_mode: {nukta_mode!r}")

    if not text:
        return ""

    # U+09DC/U+09DD/U+09DF are Unicode Composition Exclusions: NFC decomposes
    # them to base+U+09BC. Temporarily shield them when nukta_mode="preserve".
    if nukta_mode == "preserve":
        pre_chars = list(_NUKTA_PRE_TO_DEC.keys())
        shielded = text
        for i, ch in enumerate(pre_chars):
            shielded = shielded.replace(ch, f"\ue010{i}\ue011")
        s = clean_unicode(shielded, collapse_ws=collapse_ws)
        for i, ch in enumerate(pre_chars):
            s = s.replace(f"\ue010{i}\ue011", ch)
    else:
        s = clean_unicode(text, collapse_ws=collapse_ws)

    if not s:
        return ""

    if fix_bengali_ra:
        s = s.replace(BENGALI_RA, ASSAMESE_RA)

    if nukta_mode == "decomposed":
        for pre, dec in _NUKTA_PRE_TO_DEC.items():
            s = s.replace(pre, dec)
    elif nukta_mode == "precomposed":
        for dec, pre in _NUKTA_DEC_TO_PRE.items():
            s = s.replace(dec, pre)

    if fix_danda:
        s = _DOUBLE_DANDA_ASCII_RE.sub("\u0965", s)
        s = _PIPE_AS_DANDA_RE.sub(DANDA, s)
        if collapse_ws:
            # Ensure clean spacing after danda when followed by another sentence
            s = re.sub(r"([।॥])([^\s\"'”’)\]}।॥])", r"\1 \2", s)

    return s


def check_assamese_purity(text: str) -> AssamesePurityReport:
    """Audit an Assamese sample for Bengali script leakage, nukta drift, and OCR mojibake."""
    prof = script_profile(text)
    beng_ra = text.count(BENGALI_RA)
    asm_ra = text.count(ASSAMESE_RA)
    asm_wa = text.count(ASSAMESE_WA)
    beng_ba = text.count(BENGALI_BA)

    has_pre_nukta = any(pre in text for pre in _NUKTA_PRE_TO_DEC)
    has_dec_nukta = any(dec in text for dec in _NUKTA_DEC_TO_PRE)
    mixed_nukta = has_pre_nukta and has_dec_nukta

    # Normalize only nukta to decomposed for marker lookup (keeps U+09B0 intact!)
    lookup_text = text
    for pre, dec in _NUKTA_PRE_TO_DEC.items():
        lookup_text = lookup_text.replace(pre, dec)
    words = [w for w in _WORD_SPLIT_RE.split(lookup_text) if w]
    word_set = set(words)

    beng_hits = tuple(sorted(word_set & _BENGALI_ONLY_WORDS))
    asm_hits = tuple(sorted(word_set & _ASSAMESE_ONLY_WORDS))

    mojibake_score, mojibake_reasons = estimate_mojibake_score(text)
    suspected_dtp = mojibake_score >= 0.45

    issues: list[str] = []
    penalty = 0.0

    total_ra = beng_ra + asm_ra
    if beng_ra > 0:
        ra_leak_ratio = beng_ra / total_ra
        penalty += min(0.55, 0.25 + 0.30 * ra_leak_ratio)
        issues.append(f"bengali_ra_detected:{beng_ra}/{total_ra}")

    if beng_hits:
        # Weight heavily if Bengali-only function words appear without Assamese markers
        hit_penalty = min(0.45, 0.15 * len(beng_hits))
        if not asm_hits:
            hit_penalty = min(0.65, hit_penalty + 0.2)
        penalty += hit_penalty
        issues.append(f"bengali_lexical_markers:{','.join(beng_hits[:5])}")

    has_bengali_leakage = beng_ra > 0 or (len(beng_hits) >= 2 and len(beng_hits) > len(asm_hits))

    if mixed_nukta:
        penalty += 0.08
        issues.append("mixed_nukta_composition")

    if prof.devanagari > 0 and prof.bengali_assamese > 0:
        deva_ratio = prof.devanagari_ratio
        penalty += min(0.35, deva_ratio * 0.6)
        issues.append(f"devanagari_script_contamination:{prof.devanagari}")

    if suspected_dtp:
        penalty += min(0.7, mojibake_score)
        issues.append("suspected_legacy_dtp_mojibake")
        issues.extend(mojibake_reasons)

    if prof.bengali_assamese == 0 and text.strip():
        penalty = max(penalty, 0.85)
        issues.append("no_assamese_script_characters")

    purity_score = max(0.0, round(1.0 - min(1.0, penalty), 4))

    return AssamesePurityReport(
        bengali_ra_count=beng_ra,
        assamese_ra_count=asm_ra,
        assamese_wa_count=asm_wa,
        bengali_ba_count=beng_ba,
        devanagari_chars=prof.devanagari,
        bengali_assamese_chars=prof.bengali_assamese,
        latin_chars=prof.latin,
        mixed_nukta_styles=mixed_nukta,
        mojibake_score=mojibake_score,
        bengali_marker_hits=beng_hits,
        assamese_marker_hits=asm_hits,
        has_bengali_leakage=has_bengali_leakage,
        suspected_legacy_dtp=suspected_dtp,
        purity_score=purity_score,
        issues=tuple(issues),
    )
