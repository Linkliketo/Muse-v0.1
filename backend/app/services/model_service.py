"""Model list and access evaluation (PRD §4.4 with M4 entitlements)."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AI_GENERATED, NON_COMMERCIAL_NOTICE
from app.core.time import utcnow
from app.models.entities import Entitlement, ModelSeries, ModelVersion, User
from app.schemas.model import ModelSummaryOut
from app.services.entitlement_service import select_covering_entitlement

RequiredAction = Literal["none", "login", "redeem_pass", "maintenance", "coming_soon"]

PORTAL_VISIBLE_STATUSES = ("canary", "trial", "released", "maintenance", "archived")
ALL_STATUSES = ("draft", "internal") + PORTAL_VISIBLE_STATUSES


def evaluate_model_access(
    model: ModelVersion,
    user: User | None,
    entitlements: list[Entitlement] | None = None,
    series_slug: str | None = None,
) -> tuple[bool, RequiredAction]:
    is_admin = user is not None and user.role == "admin"

    if model.status in ("draft", "internal"):
        if is_admin:
            return True, "none"
        return False, "coming_soon"
    if model.status == "maintenance":
        if is_admin:
            return True, "none"
        return False, "maintenance"
    if model.status == "canary":
        # Canary gray-routing rules are not implemented in this release: keep
        # the status visible in the portal but do not allow direct use (unified
        # with POST /sessions returning 403 MODEL_NOT_AVAILABLE for non-admins).
        if is_admin:
            return True, "none"
        return False, "coming_soon"
    if model.status == "archived":
        return False, "coming_soon"

    if is_admin:
        return True, "none"

    if model.access_type == "free":
        if user is None and not model.is_guest_allowed:
            return False, "login"
        return True, "none"

    # pass_required: guest must log in; logged users need a covering valid entitlement.
    if user is None:
        return False, "login"
    selected, _has_expired = select_covering_entitlement(
        entitlements or [], model, series_slug, utcnow()
    )
    if selected is not None:
        return True, "none"
    return False, "redeem_pass"


def to_model_summary(
    model: ModelVersion,
    series_slug: str,
    user: User | None,
    entitlements: list[Entitlement] | None = None,
) -> ModelSummaryOut:
    can_use_now, required_action = evaluate_model_access(
        model, user, entitlements, series_slug
    )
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
        is_ai_generated=AI_GENERATED,
        non_commercial_notice=NON_COMMERCIAL_NOTICE,
    )


async def list_user_entitlements(db: AsyncSession, user: User | None) -> list[Entitlement]:
    if user is None:
        return []
    return list(
        (
            await db.scalars(
                select(Entitlement).where(
                    Entitlement.user_id == user.id,
                    Entitlement.status == "active",
                )
            )
        ).all()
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
    entitlements = await list_user_entitlements(db, user)
    return [
        to_model_summary(model, slug, user, entitlements) for model, slug in rows
    ]


async def get_default_voice_direct_model(db: AsyncSession) -> ModelVersion | None:
    # Include maintenance/canary so the session gate can return specific
    # MODEL_NOT_AVAILABLE; draft/internal/archived are not routable at all.
    return await db.scalar(
        select(ModelVersion)
        .where(
            ModelVersion.interaction_mode == "voice_direct",
            ModelVersion.status.in_(("trial", "released", "maintenance", "canary")),
        )
        # Prefer real-engine models (is_mock=false, e.g. muse-rivus) over mock placeholders.
        .order_by(ModelVersion.is_mock, ModelVersion.created_at, ModelVersion.model_key)
        .limit(1)
    )
