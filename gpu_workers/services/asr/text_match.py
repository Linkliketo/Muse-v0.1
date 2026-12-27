"""Text normalization and similarity matching for voice-consent verification."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_CN_DIGIT_CHARS = {
    "零": "0",
    "〇": "0",
    "○": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_CN_RUN_RE = re.compile(r"[零〇○一二三四五六七八九十百千万两]+")
_DIGIT_ONLY_RUN_RE = re.compile(r"[零〇○一二三四五六七八九]+")
_KEEP_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff零〇○一二三四五六七八九十百千万两]")


def _parse_cn_number(run: str) -> int | None:
    """Parse simple Chinese numerals such as 四千八百二十七 -> 4827."""
    total = 0
    section = 0
    number = 0
    for ch in run:
        if ch == "两":
            number = 2
        elif ch in _CN_DIGIT_CHARS:
            number = int(_CN_DIGIT_CHARS[ch])
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if unit == 10000:
                section = (section + number) * unit
                total += section
                section = 0
            else:
                if number == 0:
                    number = 1
                section += number * unit
            number = 0
        else:
            return None
    return total + section + number


def _normalize_cn_numbers(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        run = match.group(0)
        if any(u in run for u in _CN_UNITS):
            value = _parse_cn_number(run)
            if value is not None and value > 0:
                return str(value)
            return run
        if _DIGIT_ONLY_RUN_RE.fullmatch(run):
            return "".join(_CN_DIGIT_CHARS[ch] for ch in run)
        return run

    return _CN_RUN_RE.sub(repl, text)


def normalize_text(text: str) -> str:
    """Normalize challenge/transcript for robust comparison.

    - NFKC (full-width digits/letters -> ASCII)
    - lowercase
    - remove whitespace/punctuation/symbols (keep ASCII alphanumerics + CJK)
    - Chinese numeral runs -> Arabic digits (四八二七 -> 4827, 四千八百二十七 -> 4827)
    """
    if not text:
        return ""
    norm = unicodedata.normalize("NFKC", text).lower()
    norm = _KEEP_RE.sub("", norm)
    norm = _normalize_cn_numbers(norm)
    return norm


def extract_four_digits(text: str) -> str:
    """Return the first 4-digit sequence in already-normalized text, or ''."""
    match = re.search(r"\d{4}", text or "")
    return match.group(0) if match else ""


def evaluate_consent(challenge_text: str, transcript: str, threshold: float) -> dict:
    """Compute similarity and match result against the challenge phrase.

    matched = similarity >= threshold AND (expected 4-digit sequence appears in transcript
    when the challenge contains a 4-digit sequence; otherwise similarity >= threshold).
    """
    norm_challenge = normalize_text(challenge_text)
    norm_transcript = normalize_text(transcript)
    if not norm_challenge:
        similarity = 0.0
    else:
        similarity = SequenceMatcher(None, norm_challenge, norm_transcript).ratio()

    digits_expected = extract_four_digits(norm_challenge)
    first_transcript_digits = extract_four_digits(norm_transcript)
    if digits_expected:
        digits_found = digits_expected if digits_expected in norm_transcript else first_transcript_digits
        digits_matched = digits_expected in norm_transcript
    else:
        digits_found = first_transcript_digits
        digits_matched = True

    matched = bool(similarity >= threshold and digits_matched)
    return {
        "similarity": round(float(similarity), 4),
        "matched": matched,
        "threshold": float(threshold),
        "digits_expected": digits_expected,
        "digits_found": digits_found,
        "digits_matched": bool(digits_matched),
        "normalized_challenge": norm_challenge,
        "normalized_transcript": norm_transcript,
    }
