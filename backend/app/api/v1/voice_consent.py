"""Voice-clone consent endpoints: start challenge / verify spoken challenge."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_consent_verifier,
    get_current_user,
    get_db,
    get_resources,
)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, envelope
from app.core.rate_limit import enforce_rate_limit
from app.models.entities import User
from app.resources import AppResources
from app.services.consent_asr import ConsentAsrClient
from app.services.consent_service import start_voice_consent, verify_voice_consent
from app.services.persona_service import get_owned_profile
from app.services.uploads import detect_audio_type, read_upload_limited

router = APIRouter(
    prefix="/persona-profiles/{profile_id}/voice-consent", tags=["voice-consent"]
)


@router.post("/start")
async def start(
    profile_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    await enforce_rate_limit(
        settings,
        resources.redis_cache,
        bucket="consent_start_user",
        subject=user.id,
        limit=settings.consent_start_limit_per_minute,
    )
    result = await start_voice_consent(
        db, resources.redis_cache, settings, user, str(profile_id)
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/verify")
async def verify(
    profile_id: UUID,
    challenge_id: str = Form(..., min_length=1),
    audio_file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
    verifier: ConsentAsrClient = Depends(get_consent_verifier),
) -> dict:
    # Ownership check BEFORE reading/validating uploaded audio (anti-IDOR):
    # non-owners always get 404, never a 400 file error that leaks info.
    await get_owned_profile(db, user, str(profile_id))

    await enforce_rate_limit(
        settings,
        resources.redis_cache,
        bucket="consent_verify_user",
        subject=user.id,
        limit=settings.consent_verify_limit_per_minute,
    )

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    audio_data = await read_upload_limited(audio_file, max_bytes)
    audio_type = detect_audio_type(audio_data, allow_webm=True)
    if audio_type is None:
        raise AppError(
            400,
            ErrorCode.FILE_INVALID_TYPE,
            "audio_file must be WAV, MP3, OGG or WebM",
        )

    result = await verify_voice_consent(
        db,
        resources.redis_cache,
        settings,
        verifier,
        user,
        str(profile_id),
        challenge_id=challenge_id,
        audio_bytes=audio_data,
        audio_filename=f"consent{audio_type[0]}",
        audio_content_type=audio_type[1],
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
