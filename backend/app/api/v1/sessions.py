"""POST /api/v1/sessions: M1 permission gate (quota/routing/mp4 in M2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.errors import ErrorCode, envelope
from app.models.entities import User
from app.schemas.session import SessionCreateRequest
from app.services.session_service import create_session

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(
    body: SessionCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await create_session(db, user, body)
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
