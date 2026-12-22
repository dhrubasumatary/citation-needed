"""Common Unicode hygiene and script profiling utilities (zero dependencies)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Unicode blocks
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
BENGALI_ASSAMESE_RE = re.compile(r"[\u0980-\u09FF]")
ASCII_LATIN_RE = re.compile(r"[A-Za-z]")
DIGIT_RE = re.compile(r"[0-9\u0966-\u096F\u09E6-\u09EF]")

# Invisible/control chars safe to drop (keeps ZWJ U+200D / ZWNJ U+200C inside words)
_DROP_INVISIBLE_RE = re.compile(r"[\u00AD\u034F\u061C\u180E\u200B\u2060\uFEFF]")
_EDGE_ZW_RE = re.compile(r"(^|\s)[\u200C\u200D]+|[\u200C\u200D]+(\s|$)")
_MULTI_WS_RE = re.compile(r"[ \t\r\f\v]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")

# Heuristic patterns for legacy non-Unicode DTP font mojibake (e.g., Geetanjali,
# Ramdhenu, KrutiDev) and raw OCR corruption like `{r]stana{drvalaIivaSaoYaroKaa`.
_MOJIBAKE_SYMBOL_RE = re.compile(r"[{}\[\]|\\^~`<>@]")
_INTERNAL_CASE_FLIP_RE = re.compile(r"[a-z][A-Z][a-z]")
_REPLACEMENT_CHAR_RE = re.compile(r"[\uFFFD\u0000-\u0008\u000B\u000C\u000E-\u001F]")


@dataclass(frozen=True, slots=True)
class ScriptProfile:
    """Character-level script composition of a text sample."""

    total_chars: int
    letter_chars: int
    devanagari: int
    bengali_assamese: int
    latin: int
    digits: int
    other_letters: int

    @property
    def devanagari_ratio(self) -> float:
        return self.devanagari / self.letter_chars if self.letter_chars else 0.0

    @property
    def bengali_assamese_ratio(self) -> float:
        return self.bengali_assamese / self.letter_chars if self.letter_chars else 0.0

    @property
    def latin_ratio(self) -> float:
        return self.latin / self.letter_chars if self.letter_chars else 0.0


def clean_unicode(text: str, *, collapse_ws: bool = True) -> str:
    """Apply NFC normalization and clean stray invisible/control characters.

    Preserves meaningful ZWJ (U+200D) and ZWNJ (U+200C) inside words while
    removing BOMs, zero-width spaces, soft hyphens, and edge joiners.
    """
    if not text:
        return ""
    s = unicodedata.normalize("NFC", text)
    s = _DROP_INVISIBLE_RE.sub("", s)
    s = _EDGE_ZW_RE.sub(r"\1\2", s)
    if collapse_ws:
        s = _MULTI_WS_RE.sub(" ", s)
        s = _MULTI_NL_RE.sub("\n\n", s)
        s = "\n".join(line.strip() for line in s.split("\n")).strip()
    return s


def script_profile(text: str) -> ScriptProfile:
    """Compute character counts and ratios across Devanagari, Bengali-Assamese, and Latin."""
    deva = 0
    beng = 0
    latn = 0
    digits = 0
    other_letters = 0

    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x097F:
            if unicodedata.category(ch).startswith(("L", "M")):
                deva += 1
        elif 0x0980 <= cp <= 0x09FF:
            if unicodedata.category(ch).startswith(("L", "M")):
                beng += 1
        elif (0x41 <= cp <= 0x5A) or (0x61 <= cp <= 0x7A):
            latn += 1
        elif (0x30 <= cp <= 0x39) or (0x0966 <= cp <= 0x096F) or (0x09E6 <= cp <= 0x09EF):
            digits += 1
        elif unicodedata.category(ch).startswith("L"):
            other_letters += 1

    letter_chars = deva + beng + latn + other_letters
    return ScriptProfile(
        total_chars=len(text),
        letter_chars=letter_chars,
        devanagari=deva,
        bengali_assamese=beng,
        latin=latn,
        digits=digits,
        other_letters=other_letters,
    )


def estimate_mojibake_score(text: str) -> tuple[float, list[str]]:
    """Estimate probability [0, 1] that text contains OCR/legacy-DTP font gibberish.

    Specifically catches ASCII-encoded Indic DTP fonts (Geetanjali, Ramdhenu,
    Bikash, KrutiDev) that leak into web corpora and benchmarks (e.g.
    `BhashaBench-Multi` Assamese OCR artifacts like `"{r]stana{drvalaIivaSaoYaroKaa"`).
    """
    if not text or not text.strip():
        return 0.0, []

    reasons: list[str] = []
    score = 0.0

    # Replacement chars or raw ASCII control codes
    repl_count = len(_REPLACEMENT_CHAR_RE.findall(text))
    if repl_count:
        score += min(0.6, 0.25 * repl_count)
        reasons.append(f"replacement_or_control_chars:{repl_count}")

    # Dense symbol clutter inside non-code tokens
    tokens = text.split()
    non_url_tokens = [t for t in tokens if "://" not in t and not t.startswith("www.")]
    if non_url_tokens:
        sym_hits = sum(1 for t in non_url_tokens if len(_MOJIBAKE_SYMBOL_RE.findall(t)) >= 1)
        weird_word_hits = 0
        for t in non_url_tokens:
            # Words mixing braces/brackets/pipes directly with letters are classic DTP artifacts
            if re.search(r"[A-Za-z][{}\[\]|\\^~`][A-Za-z]|[{}\[\]|\\^~`][A-Za-z]{3,}", t):
                weird_word_hits += 1
        if weird_word_hits:
            ratio = weird_word_hits / len(non_url_tokens)
            score += min(0.75, 0.45 + ratio * 0.5)
            reasons.append(f"legacy_dtp_symbols_in_words:{weird_word_hits}")
        elif sym_hits / len(non_url_tokens) > 0.35 and len(non_url_tokens) >= 4:
            score += 0.3
            reasons.append(f"high_symbol_density:{sym_hits}/{len(non_url_tokens)}")

        # Abnormal mid-word uppercase flips (e.g., `drvalaIivaSaoYaroKaa`)
        flips = sum(len(_INTERNAL_CASE_FLIP_RE.findall(t)) for t in non_url_tokens)
        if flips >= 2:
            score += min(0.5, 0.2 * flips)
            reasons.append(f"abnormal_midword_case_flips:{flips}")

    return min(1.0, round(score, 4)), reasons
