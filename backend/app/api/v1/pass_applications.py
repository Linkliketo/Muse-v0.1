"""Pass application endpoints (user submit/list + admin review/approve/reject)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_admin_user,
    get_app_settings,
    get_current_user,
    get_db,
    get_email_sender,
)
from app.core.config import Settings
from app.core.errors import ErrorCode, envelope
from app.core.security import get_client_ip
from app.models.entities import User
from app.schemas.pass_applications import (
    PassApplicationApproveRequest,
    PassApplicationCreateRequest,
    PassApplicationRejectRequest,
)
from app.services.email_service import EmailSender
from app.services.pass_application_service import (
    approve_application,
    create_pass_application,
    list_admin_applications,
    list_my_applications,
    reject_application,
)

user_router = APIRouter(prefix="/pass-applications", tags=["pass-applications"])
admin_router = APIRouter(prefix="/admin/pass-applications", tags=["admin"])


@user_router.post("", status_code=status.HTTP_201_CREATED)
async def submit_application(
    body: PassApplicationCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await create_pass_application(db, user, body)
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@user_router.get("/me")
async def my_applications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    items = await list_my_applications(db, user)
    return envelope(
        {"items": [item.model_dump(mode="json") for item in items]},
        code=ErrorCode.OK,
    )


@admin_router.get("")
async def admin_list_applications(
    status: Literal["pending", "approved", "rejected"] | None = None,
    _admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    items = await list_admin_applications(db, status=status)
    return envelope(
        {"items": [item.model_dump(mode="json") for item in items]},
        code=ErrorCode.OK,
    )


@admin_router.post("/{id}/approve")
async def admin_approve_application(
    id: UUID,
    body: PassApplicationApproveRequest,
    request: Request,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    sender: EmailSender = Depends(get_email_sender),
) -> dict:
    result = await approve_application(
        db,
        settings,
        admin,
        str(id),
        body,
        sender=sender,
        ip=get_client_ip(request, settings),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@admin_router.post("/{id}/reject")
async def admin_reject_application(
    id: UUID,
    body: PassApplicationRejectRequest,
    request: Request,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    result = await reject_application(
        db, admin, str(id), body.reason, ip=get_client_ip(request, settings)
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
