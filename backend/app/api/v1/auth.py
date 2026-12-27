"""Auth endpoints: register / login / refresh + current user (/me)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db,
    get_resources,
)
from app.core.config import Settings
from app.core.errors import ErrorCode, envelope
from app.core.rate_limit import enforce_rate_limit
from app.core.security import get_client_ip
from app.models.entities import User
from app.resources import AppResources
from app.schemas.auth import AuthResponse, LoginRequest, RefreshRequest, RegisterRequest, TokenPair, UserOut
from app.services.auth_service import login_user, refresh_tokens, register_user, user_to_out

router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    client_ip = get_client_ip(request, settings)
    await enforce_rate_limit(
        settings,
        resources.redis_cache,
        bucket="register_ip",
        subject=client_ip,
        limit=settings.register_ip_limit_per_minute,
    )
    result = await register_user(
        db,
        settings,
        email=str(body.email),
        password=body.password,
        nickname=body.nickname,
        ip=client_ip,
        user_agent=request.headers.get("user-agent"),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    client_ip = get_client_ip(request, settings)
    email = str(body.email).strip().lower()
    await enforce_rate_limit(
        settings,
        resources.redis_cache,
        bucket="login_ip",
        subject=client_ip,
        limit=settings.login_ip_limit_per_minute,
    )
    await enforce_rate_limit(
        settings,
        resources.redis_cache,
        bucket="login_account",
        subject=email,
        limit=settings.login_account_limit_per_minute,
    )
    result = await login_user(
        db,
        settings,
        email=str(body.email),
        password=body.password,
        ip=client_ip,
        user_agent=request.headers.get("user-agent"),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/refresh")
async def refresh(
    body: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    result: TokenPair = await refresh_tokens(
        db,
        settings,
        refresh_token=body.refresh_token,
        ip=get_client_ip(request, settings),
        user_agent=request.headers.get("user-agent"),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@me_router.get("/me")
async def me(user: User = Depends(get_current_user)) -> dict:
    out: UserOut = user_to_out(user)
    return envelope(out.model_dump(mode="json"), code=ErrorCode.OK)


__all__ = ["AuthResponse", "me_router", "router"]
