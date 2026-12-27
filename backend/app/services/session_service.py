"""Session creation gate: canAccess with entitlements, quota, consent (M1/M4)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.time import as_utc, utcnow
from app.core.validation import (
    validate_delivery_type,
    validate_interaction_mode,
    validate_locale,
    validate_session_status,
)
from app.models.entities import (
    Entitlement,
    ModelSeries,
    ModelVersion,
    QuotaUsageDaily,
    Session,
    User,
)
from app.schemas.session import SessionCreateRequest, SessionCreated
from app.services.entitlement_service import (
    quota_limit_for,
    select_covering_entitlement,
)
from app.services.model_service import get_default_voice_direct_model
from app.services.persona_service import get_owned_profile


async def _check_model_access(
    db: AsyncSession, user: User, model: ModelVersion
) -> None:
    now = utcnow()
    if user.role == "admin":
        return
    if model.status in ("draft", "internal", "maintenance", "archived"):
        raise AppError(403, ErrorCode.MODEL_NOT_AVAILABLE, "model is not available")

    series = await db.get(ModelSeries, model.series_id)
    series_slug = series.slug if series else None
    entitlements = list(
        (
            await db.scalars(
                select(Entitlement).where(
                    Entitlement.user_id == user.id,
                    Entitlement.status == "active",
                )
            )
        ).all()
    )
    selected, has_expired = select_covering_entitlement(
        entitlements, model, series_slug, now
    )

    if model.access_type == "pass_required":
        if selected is None:
            if has_expired:
                raise AppError(
                    403,
                    ErrorCode.ENTITLEMENT_EXPIRED,
                    "pass entitlement has expired",
                )
            raise AppError(
                403,
                ErrorCode.PASS_REQUIRED,
                "an active pass entitlement covering this model is required",
            )
    else:
        # free model: an active covering tide/swell entitlement can upgrade quota.
        pass

    free_quota = model.free_user_quota if model.access_type == "free" else None
    limit = quota_limit_for(model_free_user_quota=free_quota, selected=selected)
    if limit is not None:
        usage_row = await db.scalar(
            select(QuotaUsageDaily).where(
                QuotaUsageDaily.user_id == user.id,
                QuotaUsageDaily.usage_date == now.date(),
            )
        )
        used = int(usage_row.turns_used) if usage_row else 0
        if used >= limit:
            raise AppError(429, ErrorCode.QUOTA_EXCEEDED, "daily turn quota exceeded")


async def create_session(
    db: AsyncSession, user: User, payload: SessionCreateRequest
) -> SessionCreated:
    profile = await get_owned_profile(db, user, str(payload.persona_profile_id))

    if payload.interaction_mode != "voice_direct":
        # cascade is reserved in the contract enum but NOT implemented in P0.
        raise AppError(
            400,
            ErrorCode.MODEL_UNSUPPORTED_MODE,
            "interaction_mode 'cascade' is reserved and not implemented in v0.1",
        )
    interaction_mode = validate_interaction_mode(payload.interaction_mode)
    delivery_type = validate_delivery_type(payload.delivery_type)
    locale = validate_locale(payload.locale)

    model = await get_default_voice_direct_model(db)
    if model is None:
        raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "no voice_direct model is available")
    await _check_model_access(db, user, model)

    if delivery_type not in (model.delivery_types or []):
        raise AppError(
            400,
            ErrorCode.MODEL_UNSUPPORTED_MODE,
            f"delivery_type '{delivery_type}' is not supported by this model",
        )

    # Reference-audio voice cloning is enabled by default in v0.1.
    if not profile.is_voice_consent_verified:
        raise AppError(
            403,
            ErrorCode.CONSENT_NOT_VERIFIED,
            "voice consent must be verified before using this persona profile for cloning",
        )

    now = utcnow()
    session_id = new_uuid()
    session = Session(
        id=session_id,
        user_id=user.id,
        persona_profile_id=profile.id,
        model_version_id=model.id,
        interaction_mode=interaction_mode,
        delivery_type=delivery_type,
        status=validate_session_status("created"),
        worker_session_id=None,
        locale=locale,
        created_at=now,
        updated_at=now,
        closed_at=None,
    )
    db.add(session)
    await db.commit()

    ws_path = f"/ws/v1/sessions/{session_id}" if delivery_type == "realtime_stream" else None
    return SessionCreated(
        id=session_id,
        persona_profile_id=profile.id,
        interaction_mode=session.interaction_mode,
        delivery_type=session.delivery_type,
        status=session.status,
        worker_session_id=None,
        ws_path=ws_path,
        locale=session.locale,
        created_at=as_utc(now),
    )
