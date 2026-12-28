"""Auth endpoints: email code, register / login / refresh, password reset, /me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db,
    get_email_sender,
    get_resources,
)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, envelope
from app.core.rate_limit import enforce_rate_limit
from app.core.security import get_client_ip
from app.models.entities import User
from app.resources import AppResources
from app.schemas.auth import (
    AuthResponse,
    EmailCodeRequest,
    EmailCodeSentResponse,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetResult,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)
from app.services.auth_service import (
    login_user,
    refresh_tokens,
    register_user,
    reset_password,
    user_to_out,
)
from app.services.email_code_service import consume_email_code, send_email_code
from app.services.email_service import EmailSender

router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(tags=["auth"])


@router.post("/email-code")
async def request_email_code(
    body: EmailCodeRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
    sender: EmailSender = Depends(get_email_sender),
) -> dict:
    result = await send_email_code(
        resources.redis_cache,
        settings,
        sender,
        email=str(body.email),
        purpose=body.purpose,
        ip=get_client_ip(request, settings),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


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
    normalized_email = str(body.email).strip().lower()
    await consume_email_code(
        resources.redis_cache,
        settings,
        email=normalized_email,
        purpose="register",
        code=body.email_code,
    )
    result = await register_user(
        db,
        settings,
        email=normalized_email,
        password=body.password,
        nickname=body.nickname,
        ip=client_ip,
        user_agent=request.headers.get("user-agent"),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/password-reset/request")
async def request_password_reset(
    body: PasswordResetRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
    sender: EmailSender = Depends(get_email_sender),
) -> dict:
    # Unified anti-enumeration: always send a code to the provided address and
    # return the same minimal body regardless of whether an account exists.
    result = await send_email_code(
        resources.redis_cache,
        settings,
        sender,
        email=str(body.email),
        purpose="password_reset",
        ip=get_client_ip(request, settings),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/password-reset/confirm")
async def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    normalized_email = str(body.email).strip().lower()
    await consume_email_code(
        resources.redis_cache,
        settings,
        email=normalized_email,
        purpose="password_reset",
        code=body.code,
    )
    updated = await reset_password(
        db, email=normalized_email, new_password=body.new_password
    )
    if not updated:
        # Same error as an invalid code (never reveal whether the account exists).
        raise AppError(400, ErrorCode.AUTH_CODE_INVALID, "verification code is invalid")
    return envelope(
        PasswordResetResult(is_reset=True).model_dump(mode="json"), code=ErrorCode.OK
    )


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


__all__ = ["AuthResponse", "EmailCodeSentResponse", "me_router", "router"]
