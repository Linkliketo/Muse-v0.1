"""Application-layer validation for MySQL 5.7.

MySQL 5.7 parses but does NOT enforce CHECK constraints (enforced only from
MySQL 8.0.16+). Every enum, range and cross-field invariant therefore must be
validated here (and by Pydantic at the API boundary) before writing rows.
"""

from __future__ import annotations

import re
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
PASS_TICKET_TYPES = frozenset({"tide_pass", "swell_pass"})
PASS_SCOPE_TYPES = frozenset({"restricted", "unrestricted"})
PASS_STATUSES = frozenset({"unused", "partial", "used", "revoked", "expired"})
ENTITLEMENT_STATUSES = frozenset({"active", "revoked", "expired"})
ALLOWED_TARGET_RE = re.compile(r"^(series|model):[a-z0-9][a-z0-9._-]*$")
TIDE_DURATION_MIN_HOURS = 1
TIDE_DURATION_MAX_HOURS = 8760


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


def validate_pass_ticket_type(value: str) -> str:
    return ensure_in("ticket_type", value, PASS_TICKET_TYPES)


def validate_pass_scope_type(value: str) -> str:
    return ensure_in("scope_type", value, PASS_SCOPE_TYPES)


def validate_pass_status(value: str) -> str:
    return ensure_in("status", value, PASS_STATUSES)


def validate_entitlement_status(value: str) -> str:
    return ensure_in("status", value, ENTITLEMENT_STATUSES)


def validate_allowed_targets(scope_type: str, allowed_targets: list[str]) -> list[str]:
    """Scope/targets consistency (PRD ck_passes_scope_consistency, app layer for MySQL 5.7)."""
    validate_pass_scope_type(scope_type)
    if not isinstance(allowed_targets, list):
        raise AppError(400, ErrorCode.VALIDATION_ERROR, "allowed_targets must be an array")
    cleaned: list[str] = []
    for target in allowed_targets:
        if not isinstance(target, str) or not ALLOWED_TARGET_RE.match(target):
            raise AppError(
                400,
                ErrorCode.VALIDATION_ERROR,
                f"invalid target {target!r}; expected 'series:<slug>' or 'model:<model_key>'",
            )
        if target not in cleaned:
            cleaned.append(target)
    if scope_type == "restricted" and not cleaned:
        raise AppError(
            400,
            ErrorCode.VALIDATION_ERROR,
            "restricted scope requires at least one allowed_targets entry",
        )
    if scope_type == "unrestricted" and cleaned:
        raise AppError(
            400,
            ErrorCode.VALIDATION_ERROR,
            "unrestricted scope requires empty allowed_targets",
        )
    return cleaned


def validate_pass_duration_hours(ticket_type: str, duration_hours: int | None) -> int:
    """Tide pass requires duration 1..8760 (never perpetual); swell defaults to 168."""
    validate_pass_ticket_type(ticket_type)
    if ticket_type == "tide_pass":
        if duration_hours is None:
            raise AppError(
                400,
                ErrorCode.VALIDATION_ERROR,
                "tide_pass requires duration_hours between 1 and 8760 (no perpetual pass)",
            )
        value = duration_hours
    else:
        value = 168 if duration_hours is None else duration_hours
    if not isinstance(value, int) or isinstance(value, bool):
        raise AppError(400, ErrorCode.VALIDATION_ERROR, "duration_hours must be an integer")
    if value < TIDE_DURATION_MIN_HOURS or value > TIDE_DURATION_MAX_HOURS:
        raise AppError(
            400,
            ErrorCode.VALIDATION_ERROR,
            f"duration_hours must be between {TIDE_DURATION_MIN_HOURS} and {TIDE_DURATION_MAX_HOURS}",
        )
    return value
