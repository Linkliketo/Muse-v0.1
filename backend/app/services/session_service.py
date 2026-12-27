"""Session creation gate for M1 (real worker routing + turn-mp4 land in M2)."""

from __future__ import annotations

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
from app.models.entities import Session, User
from app.schemas.session import SessionCreateRequest, SessionCreated
from app.services.model_service import ensure_model_access, get_default_voice_direct_model
from app.services.persona_service import get_owned_profile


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
    await ensure_model_access(model, user)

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
