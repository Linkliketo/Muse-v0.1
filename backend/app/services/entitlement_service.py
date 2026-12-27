"""Entitlement coverage/selection and quota helpers (PRD §4.4 / §8.4)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.constants import NON_COMMERCIAL_NOTICE
from app.core.time import as_utc
from app.models.entities import Entitlement, ModelVersion
from app.schemas.passes import EntitlementSummaryOut

PRD_PUBLIC_STATUSES = ("trial", "released")


def compute_entitlement_status(ent: Entitlement, now: datetime) -> str:
    if ent.status == "revoked":
        return "revoked"
    if ent.expires_at <= now:
        return "expired"
    return "active"


def build_entitlement_summary(
    ent: Entitlement, *, masked_pass: str | None, now: datetime
) -> EntitlementSummaryOut:
    return EntitlementSummaryOut(
        id=ent.id,
        ticket_type=ent.ticket_type,
        status=compute_entitlement_status(ent, now),
        scope_type=ent.scope_type,
        allowed_targets=list(ent.allowed_targets or []),
        is_unlimited_quota=bool(ent.is_unlimited_quota),
        max_concurrency=int(ent.max_concurrency),
        quota_config=ent.quota_config,
        starts_at=as_utc(ent.starts_at),
        expires_at=as_utc(ent.expires_at),
        source_masked_pass=masked_pass,
    )


def entitlement_covers_model(ent: Entitlement, model: ModelVersion, series_slug: str | None) -> bool:
    if ent.status != "active":
        return False
    if ent.scope_type == "unrestricted":
        # Unrestricted never bypasses status gates (checked before this call);
        # it matches all published public models only.
        return model.status in PRD_PUBLIC_STATUSES
    targets = set(ent.allowed_targets or [])
    if series_slug and f"series:{series_slug}" in targets:
        return True
    if f"model:{model.model_key}" in targets:
        return True
    return False


def _daily_turns(quota_config: dict[str, Any] | None) -> int:
    if not isinstance(quota_config, dict):
        return 0
    value = quota_config.get("daily_turns")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


def select_covering_entitlement(
    entitlements: list[Entitlement],
    model: ModelVersion,
    series_slug: str | None,
    now: datetime,
) -> tuple[Entitlement | None, bool]:
    """Return (best_valid_covering_entitlement, has_expired_covering_entitlement).

    Rules: active valid means status active and starts_at <= now < expires_at.
    - A valid covering tide_pass wins directly (latest expires_at).
    - Otherwise the covering swell_pass with the highest daily_turns wins;
      ties go to the earliest expires_at.
    - Multiple entitlements never stack.
    """
    valid: list[Entitlement] = []
    has_expired = False
    for ent in entitlements:
        if not entitlement_covers_model(ent, model, series_slug):
            continue
        if ent.starts_at <= now < ent.expires_at:
            valid.append(ent)
        elif ent.status == "active" and ent.expires_at <= now:
            has_expired = True
    if not valid:
        return None, has_expired
    tides = [e for e in valid if e.ticket_type == "tide_pass"]
    if tides:
        best_tide = max(tides, key=lambda e: e.expires_at)
        return best_tide, has_expired
    best_swell = min(
        valid,
        key=lambda e: (-_daily_turns(e.quota_config), e.expires_at),
    )
    return best_swell, has_expired


def quota_limit_for(
    *,
    model_free_user_quota: dict[str, Any] | None,
    selected: Entitlement | None,
) -> int | None:
    """Return effective daily turn limit (None = unlimited/unchecked)."""
    if selected is not None:
        if selected.is_unlimited_quota:
            return None
        config = selected.quota_config
    else:
        config = model_free_user_quota
    if not isinstance(config, dict):
        return None
    value = config.get("daily_turns")
    if isinstance(value, int) and not isinstance(value, bool):
        return max(0, value)
    return None


__all__ = [
    "NON_COMMERCIAL_NOTICE",
    "build_entitlement_summary",
    "compute_entitlement_status",
    "entitlement_covers_model",
    "quota_limit_for",
    "select_covering_entitlement",
]
