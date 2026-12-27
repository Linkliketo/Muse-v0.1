"""Model list and access evaluation (PRD §4.4 simplified for M1; entitlements in M4)."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.entities import ModelSeries, ModelVersion, User
from app.schemas.model import ModelSummaryOut

RequiredAction = Literal["none", "login", "redeem_pass", "maintenance", "coming_soon"]

PORTAL_VISIBLE_STATUSES = ("canary", "trial", "released", "maintenance", "archived")
ALL_STATUSES = ("draft", "internal") + PORTAL_VISIBLE_STATUSES


def evaluate_model_access(model: ModelVersion, user: User | None) -> tuple[bool, RequiredAction]:
    is_admin = user is not None and user.role == "admin"

    if model.status in ("draft", "internal"):
        if is_admin:
            return True, "none"
        return False, "coming_soon"
    if model.status == "maintenance":
        if is_admin:
            return True, "none"
        return False, "maintenance"
    if model.status == "archived":
        return False, "coming_soon"

    if is_admin:
        return True, "none"

    if model.access_type == "free":
        if user is None and not model.is_guest_allowed:
            return False, "login"
        return True, "none"

    # pass_required: entitlement lookup (tide/swell passes) is implemented in M4.
    if user is None:
        return False, "login"
    return False, "redeem_pass"


def to_model_summary(
    model: ModelVersion, series_slug: str, user: User | None
) -> ModelSummaryOut:
    can_use_now, required_action = evaluate_model_access(model, user)
    return ModelSummaryOut(
        id=model.id,
        model_key=model.model_key,
        version_tag=model.version_tag,
        series_slug=series_slug,
        display_name_zh=model.display_name_zh,
        display_name_en=model.display_name_en,
        description_zh=model.description_zh,
        description_en=model.description_en,
        status=model.status,
        access_type=model.access_type,
        is_guest_allowed=bool(model.is_guest_allowed),
        is_download_allowed=bool(model.is_download_allowed),
        is_mock=bool(model.is_mock),
        free_guest_quota=model.free_guest_quota,
        free_user_quota=model.free_user_quota,
        default_quota_config=model.default_quota_config,
        interaction_mode=model.interaction_mode,
        delivery_types=list(model.delivery_types or []),
        input_modalities=list(model.input_modalities or []),
        output_modalities=list(model.output_modalities or []),
        output_video_mode=model.output_video_mode,
        is_zh_supported=bool(model.is_zh_supported),
        provider_type=model.provider_type,
        adapter_type=model.adapter_type,
        render_mode=model.render_mode,
        can_use_now=can_use_now,
        required_action=required_action,
    )


async def list_model_summaries(
    db: AsyncSession, user: User | None
) -> list[ModelSummaryOut]:
    statuses = ALL_STATUSES if (user is not None and user.role == "admin") else PORTAL_VISIBLE_STATUSES
    rows = (
        await db.execute(
            select(ModelVersion, ModelSeries.slug)
            .join(ModelSeries, ModelVersion.series_id == ModelSeries.id)
            .where(ModelVersion.status.in_(statuses))
            .order_by(ModelSeries.sort_order, ModelVersion.model_key, ModelVersion.version_tag)
        )
    ).all()
    return [to_model_summary(model, slug, user) for model, slug in rows]


async def get_default_voice_direct_model(db: AsyncSession) -> ModelVersion | None:
    # Include maintenance/canary so the session gate can return specific
    # MODEL_NOT_AVAILABLE instead of a generic 503; draft/internal/archived are
    # not routable at all.
    return await db.scalar(
        select(ModelVersion)
        .where(
            ModelVersion.interaction_mode == "voice_direct",
            ModelVersion.status.in_(("trial", "released", "maintenance", "canary")),
        )
        .order_by(ModelVersion.created_at, ModelVersion.model_key)
        .limit(1)
    )


async def ensure_model_access(model: ModelVersion, user: User) -> None:
    if user.role == "admin":
        return
    if model.status in ("draft", "internal", "maintenance", "archived"):
        raise AppError(403, ErrorCode.MODEL_NOT_AVAILABLE, "model is not available")
    if model.access_type == "pass_required":
        # M4 adds entitlement/pass lookup; until then no pass can satisfy this.
        raise AppError(403, ErrorCode.ENTITLEMENT_REQUIRED, "an active pass entitlement is required")
