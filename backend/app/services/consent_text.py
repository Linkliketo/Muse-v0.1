"""Consent challenge text normalization and transcript matching."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_CHINESE_DIGITS = str.maketrans("零〇一二两三四五六七八九", "001223456789")
_NON_WORD_RE = re.compile(r"[\W_]+", re.UNICODE)
_DIGIT_RE = re.compile(r"\d")


def normalize_text(text: str) -> str:
    translated = text.translate(_CHINESE_DIGITS).lower()
    return _NON_WORD_RE.sub("", translated)


def extract_digits(text: str) -> str:
    return "".join(_DIGIT_RE.findall(normalize_text(text)))


def evaluate_transcript(
    *, challenge_text: str, expected_digits: str, transcript: str, threshold: float
) -> tuple[bool, float]:
    """Return (passed, similarity). Pass requires 4 digits present AND similarity >= threshold."""
    norm_expected = normalize_text(challenge_text)
    norm_transcript = normalize_text(transcript or "")
    if not norm_expected or not norm_transcript:
        return False, 0.0
    similarity = SequenceMatcher(None, norm_expected, norm_transcript).ratio()
    digits_found = extract_digits(transcript or "")
    digits_match = bool(expected_digits) and expected_digits in digits_found
    passed = digits_match and similarity >= threshold
    return passed, round(float(similarity), 4)
