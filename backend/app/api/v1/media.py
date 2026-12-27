"""GET /api/v1/media/{asset_id}/play: owner-checked playback with HTTP Range."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_any_token, get_db, get_storage
from app.models.entities import User
from app.services.persona_service import get_owned_media_asset
from app.services.storage import StorageService

router = APIRouter(prefix="/media", tags=["media"])

AI_LABEL_HEADERS = {
    "X-AI-Generated": "true",
    "X-Non-Commercial": "true",
}


class InvalidRange(ValueError):
    pass


def parse_range_header(header: str, size: int) -> tuple[int, int]:
    if size <= 0 or not header.startswith("bytes="):
        raise InvalidRange("unsupported range")
    spec = header[len("bytes=") :].split(",", 1)[0].strip()
    if "-" not in spec:
        raise InvalidRange("malformed range")
    start_s, end_s = spec.split("-", 1)
    try:
        if start_s == "":
            suffix = int(end_s)
            if suffix <= 0:
                raise InvalidRange("invalid suffix")
            start = max(0, size - suffix)
            end = size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1
    except ValueError as exc:
        raise InvalidRange("non-numeric range") from exc
    if start < 0 or end < start or start >= size:
        raise InvalidRange("range out of bounds")
    end = min(end, size - 1)
    return start, end


async def _empty_stream() -> AsyncIterator[bytes]:
    if False:  # pragma: no cover - keeps this an async generator
        yield b""


@router.get("/{asset_id}/play")
async def play_media(
    asset_id: UUID,
    request: Request,
    user: User = Depends(get_current_user_any_token),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage),
) -> Response:
    asset = await get_owned_media_asset(db, user, str(asset_id))
    path = await storage.existing_path(asset.file_key)
    size = (await asyncio.to_thread(path.stat)).st_size

    range_header = request.headers.get("range")
    if range_header:
        try:
            start, end = parse_range_header(range_header, size)
        except InvalidRange:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
            )
        length = end - start + 1
        headers = {
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Content-Length": str(length),
            "Accept-Ranges": "bytes",
            **AI_LABEL_HEADERS,
        }
        return StreamingResponse(
            storage.iter_range(path, start=start, length=length),
            status_code=206,
            media_type=asset.mime_type,
            headers=headers,
        )

    if size == 0:
        return Response(
            content=b"",
            status_code=200,
            media_type=asset.mime_type,
            headers={"Accept-Ranges": "bytes", "Content-Length": "0", **AI_LABEL_HEADERS},
        )
    return StreamingResponse(
        storage.iter_range(path, start=0, length=size),
        status_code=200,
        media_type=asset.mime_type,
        headers={"Accept-Ranges": "bytes", "Content-Length": str(size), **AI_LABEL_HEADERS},
    )
