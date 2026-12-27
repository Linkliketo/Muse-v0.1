"""MySQL 5.7 does not enforce CHECK constraints: test application-layer validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.core.validation import (
    validate_access_type,
    validate_challenge_status,
    validate_delivery_type,
    validate_delivery_types,
    validate_interaction_mode,
    validate_locale,
    validate_media_asset_type,
    validate_model_status,
    validate_output_config,
    validate_quota_config,
    validate_session_status,
    validate_user_role,
    validate_user_status,
)
from app.core.seed import MUSE_MODEL_SEED, SERIES_SEED
from app.schemas.auth import RegisterRequest
from app.schemas.session import SessionCreateRequest
from app.services.consent_text import evaluate_transcript, extract_digits, normalize_text
from app.services.storage import StorageService


@pytest.mark.parametrize(
    ("validator", "valid", "invalid"),
    [
        (validate_user_role, ["admin", "user"], ["root", "ADMIN", ""]),
        (validate_user_status, ["active", "banned"], ["disabled", ""]),
        (
            validate_model_status,
            ["draft", "internal", "canary", "trial", "released", "maintenance", "archived"],
            ["online", ""],
        ),
        (validate_access_type, ["free", "pass_required"], ["paid", ""]),
        (validate_interaction_mode, ["voice_direct", "cascade"], ["video", ""]),
        (validate_delivery_type, ["realtime_stream", "turn_mp4"], ["websocket", ""]),
        (validate_locale, ["zh-CN", "en-US"], ["fr-FR", ""]),
        (validate_media_asset_type, ["portrait", "ref_audio", "turn_audio", "turn_video"], ["evil"]),
        (validate_session_status, ["created", "active", "closed", "failed"], ["running"]),
        (validate_challenge_status, ["pending", "verified", "failed", "expired"], ["done"]),
    ],
)
def test_enum_validators(validator, valid, invalid) -> None:
    for value in valid:
        assert validator(value) == value
    for value in invalid:
        with pytest.raises(AppError) as exc_info:
            validator(value)
        assert exc_info.value.status_code == 400
        assert exc_info.value.code == "VALIDATION_ERROR"


def test_quota_config_validation() -> None:
    validate_quota_config(None)
    validate_quota_config({"daily_turns": 0, "daily_video_seconds": 0, "max_concurrency": 1})
    invalid_cases = [
        "not-a-dict",
        {"daily_turns": 1, "daily_video_seconds": 1},
        {"daily_turns": -1, "daily_video_seconds": 1, "max_concurrency": 1},
        {"daily_turns": 1, "daily_video_seconds": -1, "max_concurrency": 1},
        {"daily_turns": 1, "daily_video_seconds": 1, "max_concurrency": 0},
        {"daily_turns": True, "daily_video_seconds": 1, "max_concurrency": 1},
        {"daily_turns": 1.5, "daily_video_seconds": 1, "max_concurrency": 1},
    ]
    for case in invalid_cases:
        with pytest.raises(AppError) as exc_info:
            validate_quota_config(case)
        assert exc_info.value.code == "VALIDATION_ERROR"


def test_delivery_types_validation() -> None:
    assert validate_delivery_types(["realtime_stream", "turn_mp4"]) == [
        "realtime_stream",
        "turn_mp4",
    ]
    for value in ([], "turn_mp4", ["turn_mp4", "websocket"]):
        with pytest.raises(AppError):
            validate_delivery_types(value)


def test_output_config_validation_rejects_legacy_modes() -> None:
    validate_output_config(
        output_video_mode="2d_video",
        render_mode="video_mp4",
        adapter_type="video_mp4",
        provider_type="in_house",
    )
    with pytest.raises(AppError):
        validate_output_config(
            output_video_mode="3d_render",
            render_mode="video_mp4",
            adapter_type="video_mp4",
            provider_type="in_house",
        )
    with pytest.raises(AppError):
        validate_output_config(
            output_video_mode="2d_video",
            render_mode="param_stream",
            adapter_type="video_mp4",
            provider_type="in_house",
        )
    with pytest.raises(AppError):
        validate_output_config(
            output_video_mode="2d_video",
            render_mode="video_mp4",
            adapter_type="cteg_flame53",
            provider_type="in_house",
        )


def test_seed_constants_satisfy_app_validation() -> None:
    validate_model_status(MUSE_MODEL_SEED["status"])
    validate_access_type(MUSE_MODEL_SEED["access_type"])
    validate_interaction_mode(MUSE_MODEL_SEED["interaction_mode"])
    validate_delivery_types(MUSE_MODEL_SEED["delivery_types"])
    validate_output_config(
        output_video_mode=MUSE_MODEL_SEED["output_video_mode"],
        render_mode=MUSE_MODEL_SEED["render_mode"],
        adapter_type=MUSE_MODEL_SEED["adapter_type"],
        provider_type=MUSE_MODEL_SEED["provider_type"],
    )
    validate_quota_config(MUSE_MODEL_SEED["free_guest_quota"])
    validate_quota_config(MUSE_MODEL_SEED["free_user_quota"])
    validate_quota_config(MUSE_MODEL_SEED["default_quota_config"])
    assert [s["slug"] for s in SERIES_SEED] == ["mirror", "muse", "mind", "sense", "world"]


def test_pydantic_request_validation() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(email="x@example.com", password="onlyletters")
    with pytest.raises(ValidationError):
        SessionCreateRequest(
            persona_profile_id="00000000-0000-4000-8000-000000000000",
            interaction_mode="video",
            delivery_type="turn_mp4",
        )


def test_consent_text_matching_and_chinese_digits() -> None:
    challenge = "我确认授权使用本录音进行音色克隆，本次随机校验码为 4821。"
    passed, score = evaluate_transcript(
        challenge_text=challenge,
        expected_digits="4821",
        transcript=challenge,
        threshold=0.8,
    )
    assert passed is True
    assert score == 1.0

    # ASR may transcribe digits as Chinese numerals
    passed_cn, score_cn = evaluate_transcript(
        challenge_text=challenge,
        expected_digits="4821",
        transcript="我确认授权使用本录音进行音色克隆本次随机校验码为四八二一",
        threshold=0.8,
    )
    assert passed_cn is True
    assert score_cn >= 0.8
    assert extract_digits("四八二一") == "4821"

    passed_wrong_digits, _ = evaluate_transcript(
        challenge_text=challenge,
        expected_digits="4821",
        transcript=challenge.replace("4821", "1111"),
        threshold=0.8,
    )
    assert passed_wrong_digits is False

    passed_missing_digits, _ = evaluate_transcript(
        challenge_text=challenge,
        expected_digits="4821",
        transcript="我确认授权使用本录音进行音色克隆本次随机校验码为",
        threshold=0.8,
    )
    assert passed_missing_digits is False

    passed_empty, score_empty = evaluate_transcript(
        challenge_text=challenge,
        expected_digits="4821",
        transcript="",
        threshold=0.8,
    )
    assert passed_empty is False
    assert score_empty == 0.0
    assert normalize_text(" A，B！ ") == "ab"


def test_storage_blocks_path_traversal(tmp_path) -> None:
    storage = StorageService(tmp_path / "uploads")
    assert storage.resolve_key("persona_profiles/u/a.png").is_relative_to(storage.upload_dir)
    with pytest.raises(ValueError):
        storage.resolve_key("../outside.txt")
    with pytest.raises(ValueError):
        storage.resolve_key("/etc/passwd")
    with pytest.raises(ValueError):
        storage.resolve_key("")
