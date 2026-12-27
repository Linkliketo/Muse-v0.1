"""Application-layer validation for MySQL 5.7.

MySQL 5.7 parses but does NOT enforce CHECK constraints (enforced only from
MySQL 8.0.16+). Every enum, range and cross-field invariant therefore must be
validated here (and by Pydantic at the API boundary) before writing rows.
"""

from __future__ import annotations

from typing import Any

from app.core.errors import AppError, ErrorCode

USER_ROLES = frozenset({"admin", "user"})
USER_STATUSES = frozenset({"active", "banned"})
MODEL_STATUSES = frozenset(
    {"draft", "internal", "canary", "trial", "released", "maintenance", "archived"}
)
ACCESS_TYPES = frozenset({"free", "pass_required"})
INTERACTION_MODES = frozenset({"voice_direct", "cascade"})
DELIVERY_TYPES = frozenset({"realtime_stream", "turn_mp4"})
OUTPUT_VIDEO_MODES = frozenset({"2d_video"})
RENDER_MODES = frozenset({"video_mp4"})
ADAPTER_TYPES = frozenset({"video_mp4", "mock"})
PROVIDER_TYPES = frozenset({"in_house", "external_open_source"})
LOCALES = frozenset({"zh-CN", "en-US"})
THEMES = frozenset({"light", "dark"})
MEDIA_ASSET_TYPES = frozenset({"portrait", "ref_audio", "turn_audio", "turn_video"})
SESSION_STATUSES = frozenset({"created", "active", "closed", "failed"})
CHALLENGE_STATUSES = frozenset({"pending", "verified", "failed", "expired"})
QUOTA_REQUIRED_KEYS = frozenset({"daily_turns", "daily_video_seconds", "max_concurrency"})


def _invalid(field: str, value: Any, allowed: str) -> AppError:
    return AppError(400, ErrorCode.VALIDATION_ERROR, f"invalid {field}: {value!r} (allowed: {allowed})")


def ensure_in(field: str, value: str, allowed: frozenset[str]) -> str:
    if value not in allowed:
        raise _invalid(field, value, ", ".join(sorted(allowed)))
    return value


def validate_user_role(value: str) -> str:
    return ensure_in("role", value, USER_ROLES)


def validate_user_status(value: str) -> str:
    return ensure_in("status", value, USER_STATUSES)


def validate_model_status(value: str) -> str:
    return ensure_in("status", value, MODEL_STATUSES)


def validate_access_type(value: str) -> str:
    return ensure_in("access_type", value, ACCESS_TYPES)


def validate_interaction_mode(value: str) -> str:
    return ensure_in("interaction_mode", value, INTERACTION_MODES)


def validate_delivery_type(value: str) -> str:
    return ensure_in("delivery_type", value, DELIVERY_TYPES)


def validate_locale(value: str) -> str:
    return ensure_in("locale", value, LOCALES)


def validate_theme(value: str) -> str:
    return ensure_in("theme", value, THEMES)


def validate_media_asset_type(value: str) -> str:
    return ensure_in("asset_type", value, MEDIA_ASSET_TYPES)


def validate_session_status(value: str) -> str:
    return ensure_in("status", value, SESSION_STATUSES)


def validate_challenge_status(value: str) -> str:
    return ensure_in("status", value, CHALLENGE_STATUSES)


def validate_output_config(
    *, output_video_mode: str | None, render_mode: str, adapter_type: str, provider_type: str
) -> None:
    if render_mode not in RENDER_MODES:
        raise _invalid("render_mode", render_mode, ", ".join(sorted(RENDER_MODES)))
    if adapter_type not in ADAPTER_TYPES:
        raise _invalid("adapter_type", adapter_type, ", ".join(sorted(ADAPTER_TYPES)))
    if provider_type not in PROVIDER_TYPES:
        raise _invalid("provider_type", provider_type, ", ".join(sorted(PROVIDER_TYPES)))
    if output_video_mode is not None and output_video_mode not in OUTPUT_VIDEO_MODES:
        raise _invalid("output_video_mode", output_video_mode, ", ".join(sorted(OUTPUT_VIDEO_MODES)))


def validate_quota_config(value: dict[str, Any] | None, *, field: str = "quota_config") -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        raise AppError(400, ErrorCode.VALIDATION_ERROR, f"{field} must be an object")
    if not QUOTA_REQUIRED_KEYS.issubset(value.keys()):
        missing = ", ".join(sorted(QUOTA_REQUIRED_KEYS - set(value.keys())))
        raise AppError(400, ErrorCode.VALIDATION_ERROR, f"{field} missing keys: {missing}")
    for key in ("daily_turns", "daily_video_seconds"):
        raw = value.get(key)
        if not isinstance(raw, int) or isinstance(raw, bool) or raw < 0:
            raise AppError(400, ErrorCode.VALIDATION_ERROR, f"{field}.{key} must be an integer >= 0")
    max_concurrency = value.get("max_concurrency")
    if not isinstance(max_concurrency, int) or isinstance(max_concurrency, bool) or max_concurrency < 1:
        raise AppError(400, ErrorCode.VALIDATION_ERROR, f"{field}.max_concurrency must be an integer >= 1")


def validate_delivery_types(value: list[str]) -> list[str]:
    if not isinstance(value, list) or not value:
        raise AppError(400, ErrorCode.VALIDATION_ERROR, "delivery_types must be a non-empty list")
    for item in value:
        validate_delivery_type(item)
    return value
