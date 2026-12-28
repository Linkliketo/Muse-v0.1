"""Sessions: permission gate creation + M2 turn-mp4 fallback."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db,
    get_model_bridge,
    get_storage,
)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, envelope
from app.models.entities import User
from app.schemas.session import SessionCreateRequest
from app.services.model_bridge import ModelBridgeClient
from app.services.session_service import create_session, get_owned_session
from app.services.storage import StorageService
from app.services.turn_service import process_turn_mp4
from app.services.uploads import detect_audio_type, read_upload_limited

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(
    body: SessionCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    bridge: ModelBridgeClient = Depends(get_model_bridge),
    storage: StorageService = Depends(get_storage),
) -> dict:
    result = await create_session(
        db, user, body, bridge=bridge, storage=storage
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/{id}/turn-mp4")
async def turn_mp4(
    id: UUID,
    audio_file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    storage: StorageService = Depends(get_storage),
    bridge: ModelBridgeClient = Depends(get_model_bridge),
) -> dict:
    # Authorization first: non-owners always get 404 before reading the upload.
    await get_owned_session(db, user, str(id))
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    audio_data = await read_upload_limited(audio_file, max_bytes)
    audio_type = detect_audio_type(audio_data, allow_webm=True)
    if audio_type is None:
        raise AppError(
            400,
            ErrorCode.FILE_INVALID_TYPE,
            "audio_file must be WAV, MP3, OGG or WebM",
        )
    result = await process_turn_mp4(
        db,
        settings,
        storage,
        bridge,
        user,
        str(id),
        audio_bytes=audio_data,
        audio_filename=f"turn_audio{audio_type[0]}",
        audio_mime=audio_type[1],
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
