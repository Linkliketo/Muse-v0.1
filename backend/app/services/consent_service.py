"""Voice-clone consent challenge lifecycle (start + verify via pluggable ASR)."""

from __future__ import annotations

import json
import logging
import secrets
from datetime import timedelta

import redis.asyncio as aioredis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid, normalize_uuid
from app.core.time import as_utc, utcnow
from app.core.validation import validate_challenge_status
from app.models.entities import PersonaProfile, User, VoiceConsentChallenge
from app.schemas.consent import VoiceConsentStartResponse, VoiceConsentVerifyResponse
from app.services.consent_asr import ConsentAsrClient
from app.services.consent_text import evaluate_transcript
from app.services.persona_service import get_owned_profile

logger = logging.getLogger(__name__)

CHALLENGE_TEMPLATES = (
    "我确认授权使用本录音进行音色克隆，本次随机校验码为 {code}。",
    "我同意将这段声音用于角色音色克隆，校验数字是 {code}。",
    "我确认同意使用本录音进行角色音色克隆，本次校验码为 {code}。",
)

REDIS_KEY_PREFIX = "voice_consent:"


def generate_challenge() -> tuple[str, str]:
    # 1000-9999 (no leading zeros): ASR may normalize/drop leading zeros.
    code = str(1000 + secrets.randbelow(9000))
    template = secrets.choice(CHALLENGE_TEMPLATES)
    return template.format(code=code), code


def _redis_key(challenge_id: str) -> str:
    return f"{REDIS_KEY_PREFIX}{challenge_id}"


async def _mirror_challenge_to_redis(
    redis_cache: aioredis.Redis,
    settings: Settings,
    *,
    challenge_id: str,
    user_id: str,
    persona_profile_id: str,
    challenge_text: str,
    expires_at,
) -> None:
    """Best-effort mirror into Redis-C with TTL (DB remains source of truth)."""
    try:
        payload = json.dumps(
            {
                "challenge_id": challenge_id,
                "user_id": user_id,
                "persona_profile_id": persona_profile_id,
                "challenge_text": challenge_text,
                "expires_at": expires_at.isoformat(),
            },
            ensure_ascii=False,
        )
        await redis_cache.set(
            _redis_key(challenge_id), payload, ex=settings.voice_consent_ttl_seconds
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not mirror consent challenge to redis: %s", type(exc).__name__)


async def start_voice_consent(
    db: AsyncSession,
    redis_cache: aioredis.Redis,
    settings: Settings,
    user: User,
    profile_id: str,
) -> VoiceConsentStartResponse:
    profile = await get_owned_profile(db, user, profile_id)
    # Serialize concurrent starts for the same profile by locking its row first.
    # Prevents InnoDB gap-lock deadlocks (UPDATE then INSERT -> one 500) under
    # concurrent calls (e.g. React StrictMode double-mount). Each new start
    # still invalidates the previous pending challenge (single active pending).
    await db.scalar(
        select(PersonaProfile)
        .where(PersonaProfile.id == profile.id)
        .with_for_update()
    )
    now = utcnow()

    await db.execute(
        update(VoiceConsentChallenge)
        .where(
            VoiceConsentChallenge.persona_profile_id == profile.id,
            VoiceConsentChallenge.status == "pending",
        )
        .values(status="expired")
    )

    expires_at = now + timedelta(seconds=settings.voice_consent_ttl_seconds)
    challenge_text, code_digits = generate_challenge()
    challenge_id = new_uuid()
    challenge = VoiceConsentChallenge(
        id=challenge_id,
        persona_profile_id=profile.id,
        user_id=user.id,
        challenge_text=challenge_text,
        code_digits=code_digits,
        status=validate_challenge_status("pending"),
        failed_attempts=0,
        expires_at=expires_at,
        consumed_at=None,
        created_at=now,
    )
    db.add(challenge)
    await db.commit()

    await _mirror_challenge_to_redis(
        redis_cache,
        settings,
        challenge_id=challenge_id,
        user_id=user.id,
        persona_profile_id=profile.id,
        challenge_text=challenge_text,
        expires_at=expires_at,
    )
    return VoiceConsentStartResponse(
        challenge_id=challenge_id,
        challenge_text=challenge_text,
        expires_at=as_utc(expires_at),
    )


async def verify_voice_consent(
    db: AsyncSession,
    redis_cache: aioredis.Redis,
    settings: Settings,
    verifier: ConsentAsrClient,
    user: User,
    profile_id: str,
    *,
    challenge_id: str,
    audio_bytes: bytes,
    audio_filename: str,
    audio_content_type: str,
) -> VoiceConsentVerifyResponse:
    profile = await get_owned_profile(db, user, profile_id)
    canonical_challenge_id = normalize_uuid(challenge_id)
    if canonical_challenge_id is None:
        raise AppError(400, ErrorCode.CONSENT_CHALLENGE_INVALID, "invalid or unknown challenge")

    challenge = await db.scalar(
        select(VoiceConsentChallenge).where(
            VoiceConsentChallenge.id == canonical_challenge_id,
            VoiceConsentChallenge.user_id == user.id,
            VoiceConsentChallenge.persona_profile_id == profile.id,
        )
    )
    now = utcnow()
    if (
        challenge is None
        or challenge.status != "pending"
        or challenge.consumed_at is not None
        or challenge.expires_at <= now
    ):
        raise AppError(400, ErrorCode.CONSENT_CHALLENGE_INVALID, "challenge is invalid or expired")

    # Call the pluggable ASR service (no model libraries are imported in backend).
    transcript = await verifier.transcribe(
        audio=audio_bytes,
        filename=audio_filename,
        content_type=audio_content_type,
        challenge_text=challenge.challenge_text,
        language="zh",
    )
    passed, match_score = evaluate_transcript(
        challenge_text=challenge.challenge_text,
        expected_digits=challenge.code_digits,
        transcript=transcript,
        threshold=settings.consent_match_threshold,
    )

    # Lock the challenge row to guarantee single-use under concurrency.
    locked = await db.scalar(
        select(VoiceConsentChallenge)
        .where(VoiceConsentChallenge.id == canonical_challenge_id)
        .with_for_update()
    )
    now = utcnow()
    if (
        locked is None
        or locked.status != "pending"
        or locked.consumed_at is not None
        or locked.expires_at <= now
    ):
        await db.rollback()
        raise AppError(400, ErrorCode.CONSENT_CHALLENGE_INVALID, "challenge is invalid or expired")

    if not passed:
        locked.failed_attempts = int(locked.failed_attempts or 0) + 1
        if locked.failed_attempts >= settings.voice_consent_max_attempts:
            locked.status = validate_challenge_status("failed")
        await db.commit()
        raise AppError(
            422,
            ErrorCode.CONSENT_VERIFICATION_FAILED,
            "spoken challenge did not match; please start a new challenge and try again",
        )

    locked.status = validate_challenge_status("verified")
    locked.consumed_at = now
    locked_profile = await db.get(PersonaProfile, profile.id)
    if locked_profile is None:
        await db.rollback()
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "persona profile not found")
    locked_profile.is_voice_consent_verified = True
    locked_profile.voice_consent_at = now
    locked_profile.updated_at = now
    await db.commit()

    try:
        await redis_cache.delete(_redis_key(canonical_challenge_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not delete consent challenge from redis: %s", type(exc).__name__)

    return VoiceConsentVerifyResponse(
        is_voice_consent_verified=True,
        voice_consent_at=as_utc(now),
        match_score=match_score,
    )


__all__ = [
    "CHALLENGE_TEMPLATES",
    "generate_challenge",
    "start_voice_consent",
    "verify_voice_consent",
]
