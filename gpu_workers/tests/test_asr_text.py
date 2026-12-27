from __future__ import annotations

import sys
from pathlib import Path

GPU_WORKERS_DIR = Path(__file__).resolve().parents[1]
if str(GPU_WORKERS_DIR) not in sys.path:
    sys.path.insert(0, str(GPU_WORKERS_DIR))

from services.asr.text_match import evaluate_consent, extract_four_digits, normalize_text  # noqa: E402


CHALLENGE = "我同意使用我的声音进行科研预览，授权编号是 4827。"


def test_normalize_removes_punctuation_and_fullwidth() -> None:
    assert normalize_text("  授权编号是 ４８２７！") == "授权编号是4827"
    assert normalize_text("授权编号是 4 8 2 7 。") == "授权编号是4827"


def test_normalize_chinese_numerals() -> None:
    assert normalize_text("授权编号是四八二七") == "授权编号是4827"
    assert normalize_text("授权编号是四千八百二十七") == "授权编号是4827"
    assert normalize_text("授权编号是九千一百五十三") == "授权编号是9153"


def test_extract_four_digits() -> None:
    assert extract_four_digits(normalize_text("编号4827")) == "4827"
    assert extract_four_digits(normalize_text("没有数字")) == ""


def test_exact_match_passes() -> None:
    result = evaluate_consent(CHALLENGE, "我同意使用我的声音进行科研预览，授权编号是4827。", 0.80)
    assert result["similarity"] == 1.0
    assert result["digits_expected"] == "4827"
    assert result["digits_found"] == "4827"
    assert result["digits_matched"] is True
    assert result["matched"] is True


def test_chinese_numeral_transcript_passes() -> None:
    result = evaluate_consent(CHALLENGE, "我同意使用我的声音进行科研预览，授权编号是四千八百二十七。", 0.80)
    assert result["digits_found"] == "4827"
    assert result["digits_matched"] is True
    assert result["similarity"] == 1.0
    assert result["matched"] is True


def test_wrong_digits_fails_even_with_high_similarity() -> None:
    result = evaluate_consent(CHALLENGE, "我同意使用我的声音进行科研预览，授权编号是9153。", 0.80)
    assert result["similarity"] >= 0.80
    assert result["digits_expected"] == "4827"
    assert result["digits_found"] == "9153"
    assert result["digits_matched"] is False
    assert result["matched"] is False


def test_missing_digits_fails() -> None:
    result = evaluate_consent(CHALLENGE, "我同意使用我的声音进行科研预览。", 0.80)
    assert result["digits_matched"] is False
    assert result["matched"] is False


def test_low_similarity_fails() -> None:
    result = evaluate_consent(CHALLENGE, "今天天气不错4827", 0.80)
    assert result["similarity"] < 0.80
    assert result["matched"] is False


def test_transcript_with_asr_errors_may_still_pass() -> None:
    result = evaluate_consent(CHALLENGE, "我同意使用我的声音进行科研预览授权编号是4827", 0.80)
    assert result["similarity"] == 1.0
    assert result["matched"] is True
