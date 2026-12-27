"""Persona profile CRUD endpoints (multipart upload, owner-only, anti-IDOR)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db,
    get_storage,
)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, envelope
from app.models.entities import User
from app.services.persona_service import (
    create_persona_profile,
    delete_persona_profile,
    get_persona_profile_out,
    list_persona_profiles,
)
from app.services.storage import StorageService
from app.services.uploads import detect_audio_type, detect_image_type, read_upload_limited

router = APIRouter(prefix="/persona-profiles", tags=["persona-profiles"])


@router.get("")
async def list_profiles(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    items = await list_persona_profiles(db, user)
    return envelope(
        {"items": [item.model_dump(mode="json") for item in items]},
        code=ErrorCode.OK,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_profile(
    name: str = Form(..., min_length=1, max_length=64),
    portrait_file: UploadFile = File(...),
    ref_audio_file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    portrait_data = await read_upload_limited(portrait_file, max_bytes)
    portrait_type = detect_image_type(portrait_data)
    if portrait_type is None:
        raise AppError(
            400,
            ErrorCode.FILE_INVALID_TYPE,
            "portrait_file must be a JPG, PNG or WebP image",
        )

    ref_audio_data = await read_upload_limited(ref_audio_file, max_bytes)
    audio_type = detect_audio_type(ref_audio_data, allow_webm=False)
    if audio_type is None:
        raise AppError(
            400,
            ErrorCode.FILE_INVALID_TYPE,
            "ref_audio_file must be a WAV, MP3 or OGG audio file",
        )

    profile = await create_persona_profile(
        db,
        storage,
        user,
        name=name,
        portrait_data=portrait_data,
        portrait_ext=portrait_type[0],
        portrait_mime=portrait_type[1],
        ref_audio_data=ref_audio_data,
        ref_audio_ext=audio_type[0],
        ref_audio_mime=audio_type[1],
    )
    return envelope(profile.model_dump(mode="json"), code=ErrorCode.OK)


@router.get("/{id}")
async def get_profile(
    id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    profile = await get_persona_profile_out(db, user, str(id))
    return envelope(profile.model_dump(mode="json"), code=ErrorCode.OK)


@router.delete("/{id}")
async def delete_profile(
    id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage),
) -> dict:
    await delete_persona_profile(db, storage, user, str(id))
    return envelope({"deleted": True}, code=ErrorCode.OK)
