"""Admin endpoints: model lifecycle management and pass batch management."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_admin_user,
    get_app_settings,
    get_db,
)
from app.core.config import Settings
from app.core.errors import ErrorCode, envelope
from app.core.security import get_client_ip
from app.models.entities import User
from app.schemas.admin import AdminModelPatchRequest
from app.schemas.passes import PassBatchCreateRequest
from app.services.admin_service import get_admin_model, list_admin_models, update_admin_model
from app.services.pass_service import (
    generate_pass_batch,
    list_pass_batches,
    list_passes,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/models")
async def admin_list_models(
    _admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    items = await list_admin_models(db)
    return envelope(
        {"items": [item.model_dump(mode="json") for item in items]}, code=ErrorCode.OK
    )


@router.get("/models/{id}")
async def admin_get_model(
    id: UUID,
    _admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    item = await get_admin_model(db, str(id))
    return envelope(item.model_dump(mode="json"), code=ErrorCode.OK)


@router.patch("/models/{id}")
async def admin_patch_model(
    id: UUID,
    body: AdminModelPatchRequest,
    request: Request,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    item = await update_admin_model(
        db,
        admin,
        str(id),
        body,
        ip=get_client_ip(request, settings),
    )
    return envelope(item.model_dump(mode="json"), code=ErrorCode.OK)


@router.get("/passes")
async def admin_list_passes(
    batch_id: UUID | None = None,
    ticket_type: Literal["tide_pass", "swell_pass"] | None = None,
    status_filter: Literal["unused", "partial", "used", "revoked", "expired"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await list_passes(
        db,
        batch_id=str(batch_id) if batch_id else None,
        ticket_type=ticket_type,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/passes", status_code=status.HTTP_201_CREATED)
async def admin_create_passes(
    body: PassBatchCreateRequest,
    request: Request,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    result = await generate_pass_batch(
        db,
        settings,
        admin,
        body,
        ip=get_client_ip(request, settings),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.get("/passes/batches")
async def admin_list_pass_batches(
    _admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await list_pass_batches(db)
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
