"""GET /api/v1/models: portal model list with per-principal access evaluation."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_optional_user
from app.core.errors import ErrorCode, envelope
from app.models.entities import User
from app.services.model_service import list_model_summaries

router = APIRouter(tags=["models"])


@router.get("/models")
async def list_models(
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    items = await list_model_summaries(db, user)
    return envelope(
        {"items": [item.model_dump(mode="json") for item in items]},
        code=ErrorCode.OK,
    )
