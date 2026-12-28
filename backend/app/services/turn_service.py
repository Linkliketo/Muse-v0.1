"""M2 turn-mp4 fallback: bridge generation, storage, media assets, quota settle."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.time import utcnow
from app.core.validation import validate_media_asset_type
from app.models.entities import (
    MediaAsset,
    ModelVersion,
    QuotaUsageDaily,
    User,
)
from app.schemas.session import TurnMp4ResponseOut
from app.services.model_bridge import ALLOWED_AUDIO_MIME, ModelBridgeClient
from app.services.model_service import get_default_voice_direct_model
from app.services.persona_service import get_owned_profile
from app.services.session_service import (
    check_model_access,
    create_worker_session,
    ensure_model_engine_available,
    get_owned_session,
)
from app.services.storage import StorageService

logger = logging.getLogger(__name__)


async def increment_usage(
    db: AsyncSession, *, user_id: str, usage_date: date, duration_ms: int
) -> None:
    video_seconds = max(0, (duration_ms + 999) // 1000)
    now = utcnow()
    # Serialize per-user quota updates (avoids concurrent insert races on the
    # unique (user_id, usage_date) row and prevents quota over/under counting).
    await db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    row = await db.scalar(
        select(QuotaUsageDaily)
        .where(
            QuotaUsageDaily.user_id == user_id,
            QuotaUsageDaily.usage_date == usage_date,
        )
        .with_for_update()
    )
    if row is None:
        row = QuotaUsageDaily(
            id=new_uuid(),
            user_id=user_id,
            guest_session_id=None,
            subject_ip=None,
            usage_date=usage_date,
            turns_used=1,
            video_seconds_used=video_seconds,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.turns_used = int(row.turns_used) + 1
        row.video_seconds_used = int(row.video_seconds_used) + video_seconds
        row.updated_at = now


async def process_turn_mp4(
    db: AsyncSession,
    settings: Settings,
    storage: StorageService,
    bridge: ModelBridgeClient,
    user: User,
    session_id: str,
    *,
    audio_bytes: bytes,
    audio_filename: str,
    audio_mime: str,
) -> TurnMp4ResponseOut:
    user_id = user.id
    session = await get_owned_session(db, user, session_id)
    if session.delivery_type != "turn_mp4":
        raise AppError(
            400,
            ErrorCode.MODEL_UNSUPPORTED_MODE,
            "session was not created with delivery_type='turn_mp4'",
        )
    profile = await get_owned_profile(db, user, session.persona_profile_id)
    if not profile.is_voice_consent_verified:
        raise AppError(
            403,
            ErrorCode.CONSENT_NOT_VERIFIED,
            "voice consent must be verified before generating replies",
        )
    model = (
        await db.get(ModelVersion, session.model_version_id)
        if session.model_version_id
        else await get_default_voice_direct_model(db)
    )
    if model is None:
        raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "no voice_direct model is available")
    ensure_model_engine_available(model)
    await check_model_access(db, user, model)

    worker_session_id = session.worker_session_id
    if not worker_session_id:
        worker_session_id = await create_worker_session(
            bridge,
            storage,
            session_id=session.id,
            profile=profile,
            locale=session.locale,
        )
        session.worker_session_id = worker_session_id
        session.updated_at = utcnow()
        await db.commit()

    turn_id = new_uuid()
    result = await bridge.turn_mp4(
        worker_session_id,
        audio_bytes=audio_bytes,
        audio_filename=audio_filename,
        audio_mime=audio_mime,
        turn_id=turn_id,
    )
    audio_ext = ALLOWED_AUDIO_MIME.get(result.audio_mime_type)
    if audio_ext is None or result.video_mime_type != "video/mp4":
        logger.warning("turn_mp4 returned unsupported media types")
        raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "model service returned invalid media")

    audio_key = f"outputs/sessions/{session.id}/turns/{turn_id}/audio{audio_ext}"
    video_key = f"outputs/sessions/{session.id}/turns/{turn_id}/video.mp4"
    try:
        await storage.save_bytes(audio_key, result.audio_bytes)
        await storage.save_bytes(video_key, result.video_bytes)
    except Exception as exc:  # noqa: BLE001
        logger.warning("failed to store generated media: %s", type(exc).__name__)
        await storage.delete(audio_key)
        await storage.delete(video_key)
        raise AppError(503, ErrorCode.INTERNAL_ERROR, "failed to store generated media") from exc

    now = utcnow()
    audio_asset = MediaAsset(
        id=new_uuid(),
        user_id=user_id,
        persona_profile_id=profile.id,
        asset_type=validate_media_asset_type("turn_audio"),
        file_key=audio_key,
        mime_type=result.audio_mime_type,
        size_bytes=len(result.audio_bytes),
        created_at=now,
    )
    video_asset = MediaAsset(
        id=new_uuid(),
        user_id=user_id,
        persona_profile_id=profile.id,
        asset_type=validate_media_asset_type("turn_video"),
        file_key=video_key,
        mime_type="video/mp4",
        size_bytes=len(result.video_bytes),
        created_at=now,
    )
    try:
        db.add_all([audio_asset, video_asset])
        await increment_usage(
            db, user_id=user_id, usage_date=now.date(), duration_ms=result.duration_ms
        )
        await db.commit()
    except Exception:
        await db.rollback()
        await storage.delete(audio_key)
        await storage.delete(video_key)
        raise

    return TurnMp4ResponseOut(
        turn_id=turn_id,
        reply_text=result.reply_text,
        audio_url=f"/api/v1/media/{audio_asset.id}/play",
        video_mp4_url=f"/api/v1/media/{video_asset.id}/play",
        duration_ms=result.duration_ms,
        is_ai_generated=True,
    )
