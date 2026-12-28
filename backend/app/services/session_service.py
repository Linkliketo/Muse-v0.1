"""Session creation gate + M2 worker session creation."""

from __future__ import annotations

import asyncio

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
    PersonaProfile,
    QuotaUsageDaily,
    Session,
    User,
)
from app.schemas.session import SessionCreateRequest, SessionCreated
from app.services.entitlement_service import quota_limit_for, select_covering_entitlement
from app.services.model_bridge import ModelBridgeClient
from app.services.model_service import get_default_voice_direct_model
from app.services.persona_service import get_owned_profile
from app.services.storage import StorageService
from app.services.uploads import detect_audio_type, detect_image_type


async def check_model_access(db: AsyncSession, user: User, model: ModelVersion) -> None:
    """Re-check model status, entitlement coverage and daily turn quota."""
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
                raise AppError(403, ErrorCode.ENTITLEMENT_EXPIRED, "pass entitlement has expired")
            raise AppError(
                403,
                ErrorCode.PASS_REQUIRED,
                "an active pass entitlement covering this model is required",
            )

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


async def create_worker_session(
    bridge: ModelBridgeClient,
    storage: StorageService,
    *,
    session_id: str,
    profile: PersonaProfile,
    locale: str,
) -> str:
    portrait_path = await storage.existing_path(profile.portrait_file_key)
    audio_path = await storage.existing_path(profile.ref_audio_file_key)
    portrait_bytes = await asyncio.to_thread(portrait_path.read_bytes)
    audio_bytes = await asyncio.to_thread(audio_path.read_bytes)
    portrait_type = detect_image_type(portrait_bytes)
    audio_type = detect_audio_type(audio_bytes, allow_webm=True)
    if portrait_type is None or audio_type is None:
        raise AppError(400, ErrorCode.FILE_INVALID_TYPE, "persona profile media is invalid")
    return await bridge.create_session(
        session_id=session_id,
        persona_profile_id=profile.id,
        locale=locale,
        portrait_bytes=portrait_bytes,
        portrait_filename=f"portrait{portrait_type[0]}",
        portrait_mime=portrait_type[1],
        ref_audio_bytes=audio_bytes,
        ref_audio_filename=f"ref_audio{audio_type[0]}",
        ref_audio_mime=audio_type[1],
    )


def ensure_model_engine_available(model: ModelVersion) -> None:
    if bool(model.is_mock) or model.adapter_type == "mock":
        raise AppError(
            503,
            ErrorCode.MODEL_UNAVAILABLE,
            f"model '{model.model_key}' has no inference engine yet (mock placeholder); "
            "please use the Muse voice_direct model",
        )


async def resolve_session_model(
    db: AsyncSession, user: User, model_version_id: str | None
) -> ModelVersion:
    if model_version_id:
        model = await db.get(ModelVersion, str(model_version_id))
        if model is None:
            raise AppError(404, ErrorCode.MODEL_NOT_FOUND, "model version not found")
    else:
        model = await get_default_voice_direct_model(db)
        if model is None:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "no voice_direct model is available")

    if user.role == "admin":
        if model.status == "archived":
            raise AppError(403, ErrorCode.MODEL_NOT_AVAILABLE, "model is archived")
    elif model.status not in ("trial", "released"):
        raise AppError(403, ErrorCode.MODEL_NOT_AVAILABLE, "model is not online")
    ensure_model_engine_available(model)
    return model


async def get_owned_session(db: AsyncSession, user: User, session_id: str) -> Session:
    session = await db.scalar(
        select(Session).where(
            Session.id == str(session_id),
            Session.user_id == user.id,
        )
    )
    if session is None:
        # Non-owner and nonexistent both return 404 (anti-IDOR).
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "session not found")
    return session


async def create_session(
    db: AsyncSession,
    user: User,
    payload: SessionCreateRequest,
    *,
    bridge: ModelBridgeClient,
    storage: StorageService,
) -> SessionCreated:
    profile = await get_owned_profile(db, user, str(payload.persona_profile_id))

    if payload.interaction_mode != "voice_direct":
        raise AppError(
            400,
            ErrorCode.MODEL_UNSUPPORTED_MODE,
            "interaction_mode 'cascade' is reserved and not implemented in v0.1",
        )
    interaction_mode = validate_interaction_mode(payload.interaction_mode)
    delivery_type = validate_delivery_type(payload.delivery_type)
    locale = validate_locale(payload.locale)

    # Authorization before model routing: profile ownership already checked;
    # now voice-consent gate (PR review order: profile/consent -> model 404 ->
    # status 403 -> mock 503 -> entitlement/quota -> bridge).
    if not profile.is_voice_consent_verified:
        raise AppError(
            403,
            ErrorCode.CONSENT_NOT_VERIFIED,
            "voice consent must be verified before using this persona profile for cloning",
        )

    model = await resolve_session_model(
        db, user, str(payload.model_version_id) if payload.model_version_id else None
    )
    await check_model_access(db, user, model)

    if delivery_type not in (model.delivery_types or []):
        raise AppError(
            400,
            ErrorCode.MODEL_UNSUPPORTED_MODE,
            f"delivery_type '{delivery_type}' is not supported by this model",
        )

    session_id = new_uuid()
    # Create the worker session first; bridge failures surface as 503 MODEL_UNAVAILABLE
    # without persisting a broken session row.
    worker_session_id = await create_worker_session(
        bridge, storage, session_id=session_id, profile=profile, locale=locale
    )

    now = utcnow()
    session = Session(
        id=session_id,
        user_id=user.id,
        persona_profile_id=profile.id,
        model_version_id=model.id,
        interaction_mode=interaction_mode,
        delivery_type=delivery_type,
        status=validate_session_status("created"),
        worker_session_id=worker_session_id,
        locale=locale,
        created_at=now,
        updated_at=now,
        closed_at=None,
    )
    try:
        db.add(session)
        await db.commit()
    except Exception:
        await db.rollback()
        try:
            await bridge.close_session(worker_session_id)
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
        raise

    ws_path = f"/ws/v1/sessions/{session_id}" if delivery_type == "realtime_stream" else None
    return SessionCreated(
        id=session_id,
        persona_profile_id=profile.id,
        model_version_id=model.id,
        interaction_mode=session.interaction_mode,
        delivery_type=session.delivery_type,
        status=session.status,
        worker_session_id=worker_session_id,
        ws_path=ws_path,
        locale=session.locale,
        created_at=as_utc(now),
    )
