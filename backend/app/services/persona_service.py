"""Persona profile CRUD + media asset ownership (anti-IDOR)."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.time import as_utc, utcnow
from app.core.validation import validate_media_asset_type
from app.models.entities import MediaAsset, PersonaProfile, Session, User, VoiceConsentChallenge
from app.schemas.persona import PersonaProfileOut
from app.services.storage import StorageService


def _profile_out(profile: PersonaProfile, assets: dict[str, MediaAsset]) -> PersonaProfileOut:
    portrait = assets.get("portrait")
    ref_audio = assets.get("ref_audio")
    return PersonaProfileOut(
        id=profile.id,
        user_id=profile.user_id,
        name=profile.name,
        portrait_file_key=profile.portrait_file_key,
        ref_audio_file_key=profile.ref_audio_file_key,
        portrait_url=f"/api/v1/media/{portrait.id}/play" if portrait else "",
        ref_audio_url=f"/api/v1/media/{ref_audio.id}/play" if ref_audio else "",
        is_voice_consent_verified=bool(profile.is_voice_consent_verified),
        voice_consent_at=as_utc(profile.voice_consent_at),
        created_at=as_utc(profile.created_at),
        updated_at=as_utc(profile.updated_at),
    )


async def _load_assets_for_profiles(
    db: AsyncSession, profile_ids: Sequence[str]
) -> dict[str, dict[str, MediaAsset]]:
    result: dict[str, dict[str, MediaAsset]] = {pid: {} for pid in profile_ids}
    if not profile_ids:
        return result
    assets = (
        await db.scalars(
            select(MediaAsset).where(MediaAsset.persona_profile_id.in_(list(profile_ids)))
        )
    ).all()
    for asset in assets:
        if asset.persona_profile_id in result:
            result[asset.persona_profile_id][asset.asset_type] = asset
    return result


async def get_owned_profile(db: AsyncSession, user: User, profile_id: str) -> PersonaProfile:
    profile = await db.scalar(
        select(PersonaProfile).where(
            PersonaProfile.id == str(profile_id),
            PersonaProfile.user_id == user.id,
        )
    )
    if profile is None:
        # Non-owner and nonexistent both return 404 to avoid existence leaks (anti-IDOR).
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "persona profile not found")
    return profile


async def list_persona_profiles(db: AsyncSession, user: User) -> list[PersonaProfileOut]:
    profiles = (
        await db.scalars(
            select(PersonaProfile)
            .where(PersonaProfile.user_id == user.id)
            .order_by(PersonaProfile.created_at.desc())
        )
    ).all()
    assets_map = await _load_assets_for_profiles(db, [p.id for p in profiles])
    return [_profile_out(p, assets_map.get(p.id, {})) for p in profiles]


async def get_persona_profile_out(
    db: AsyncSession, user: User, profile_id: str
) -> PersonaProfileOut:
    profile = await get_owned_profile(db, user, profile_id)
    assets_map = await _load_assets_for_profiles(db, [profile.id])
    return _profile_out(profile, assets_map.get(profile.id, {}))


async def create_persona_profile(
    db: AsyncSession,
    storage: StorageService,
    user: User,
    *,
    name: str,
    portrait_data: bytes,
    portrait_ext: str,
    portrait_mime: str,
    ref_audio_data: bytes,
    ref_audio_ext: str,
    ref_audio_mime: str,
) -> PersonaProfileOut:
    cleaned_name = name.strip()
    if not cleaned_name or len(cleaned_name) > 64:
        raise AppError(422, ErrorCode.VALIDATION_ERROR, "name must be 1-64 characters")

    now = utcnow()
    profile_id = new_uuid()
    portrait_key = f"persona_profiles/{user.id}/{profile_id}_portrait{portrait_ext}"
    ref_audio_key = f"persona_profiles/{user.id}/{profile_id}_ref_audio{ref_audio_ext}"

    portrait_asset = MediaAsset(
        id=new_uuid(),
        user_id=user.id,
        persona_profile_id=profile_id,
        asset_type=validate_media_asset_type("portrait"),
        file_key=portrait_key,
        mime_type=portrait_mime,
        size_bytes=len(portrait_data),
        created_at=now,
    )
    ref_audio_asset = MediaAsset(
        id=new_uuid(),
        user_id=user.id,
        persona_profile_id=profile_id,
        asset_type=validate_media_asset_type("ref_audio"),
        file_key=ref_audio_key,
        mime_type=ref_audio_mime,
        size_bytes=len(ref_audio_data),
        created_at=now,
    )
    profile = PersonaProfile(
        id=profile_id,
        user_id=user.id,
        name=cleaned_name,
        portrait_file_key=portrait_key,
        ref_audio_file_key=ref_audio_key,
        is_voice_consent_verified=False,
        voice_consent_at=None,
        created_at=now,
        updated_at=now,
    )

    await storage.save_bytes(portrait_key, portrait_data)
    await storage.save_bytes(ref_audio_key, ref_audio_data)
    try:
        db.add(profile)
        await db.flush()  # profile row must exist before media_assets FK rows
        db.add_all([portrait_asset, ref_audio_asset])
        await db.commit()
    except Exception:
        await db.rollback()
        await storage.delete(portrait_key)
        await storage.delete(ref_audio_key)
        raise

    return _profile_out(profile, {"portrait": portrait_asset, "ref_audio": ref_audio_asset})


async def delete_persona_profile(
    db: AsyncSession, storage: StorageService, user: User, profile_id: str
) -> None:
    profile = await get_owned_profile(db, user, profile_id)
    assets = (
        await db.scalars(select(MediaAsset).where(MediaAsset.persona_profile_id == profile.id))
    ).all()
    file_keys = [a.file_key for a in assets] + [profile.portrait_file_key, profile.ref_audio_file_key]

    # Delete dependent rows in one transaction before the profile: MySQL FK
    # fk_sessions_persona_profile_id is RESTRICT, so leaving sessions would
    # raise IntegrityError (HTTP 500). M2/M3 may switch to soft-delete later.
    await db.execute(delete(Session).where(Session.persona_profile_id == profile.id))
    await db.execute(
        delete(VoiceConsentChallenge).where(VoiceConsentChallenge.persona_profile_id == profile.id)
    )
    await db.execute(delete(MediaAsset).where(MediaAsset.persona_profile_id == profile.id))
    await db.delete(profile)
    await db.commit()

    for key in dict.fromkeys(file_keys):
        await storage.delete(key)


async def get_owned_media_asset(db: AsyncSession, user: User, asset_id: str) -> MediaAsset:
    asset = await db.get(MediaAsset, str(asset_id))
    if asset is None:
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "media not found")
    if asset.user_id != user.id and user.role != "admin":
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "media not found")
    return asset
