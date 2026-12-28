"""Shared FastAPI dependencies (DB session, auth, storage, consent ASR)."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.security import ACCESS_TOKEN_TYPE, decode_token
from app.models.entities import User
from app.resources import AppResources
from app.services.consent_asr import ConsentAsrClient
from app.services.email_service import EmailSender
from app.services.model_bridge import ModelBridgeClient
from app.services.storage import StorageService

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_resources(request: Request) -> AppResources:
    return request.app.state.resources


def get_storage(request: Request) -> StorageService:
    return request.app.state.storage


def get_consent_verifier(request: Request) -> ConsentAsrClient:
    return request.app.state.consent_verifier


def get_email_sender(request: Request) -> EmailSender:
    return request.app.state.email_sender


def get_model_bridge(request: Request) -> ModelBridgeClient:
    return request.app.state.model_bridge


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    resources: AppResources = request.app.state.resources
    async with resources.session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def _user_from_token(db: AsyncSession, settings: Settings, token: str) -> User:
    payload = decode_token(token, ACCESS_TOKEN_TYPE, settings)
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid token subject")
    user = await db.get(User, user_id)
    if user is None:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "user no longer exists")
    if user.status != "active":
        raise AppError(403, ErrorCode.AUTH_FORBIDDEN, "account is disabled")
    return user


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, ErrorCode.AUTH_REQUIRED, "authentication required")
    return await _user_from_token(db, settings, credentials.credentials)


async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User | None:
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer":
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid authorization scheme")
    return await _user_from_token(db, settings, credentials.credentials)


async def get_current_user_any_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Accept Authorization: Bearer or ?token=<access_token> (for media/WS elements)."""
    token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    if not token:
        token = request.query_params.get("token")
    if not token:
        raise AppError(401, ErrorCode.AUTH_REQUIRED, "authentication required")
    return await _user_from_token(db, settings, token)


async def get_pass_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Pass endpoints: any missing/invalid auth returns 401 PASS_LOGIN_REQUIRED."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, ErrorCode.PASS_LOGIN_REQUIRED, "login required to use passes")
    try:
        return await _user_from_token(db, settings, credentials.credentials)
    except AppError as exc:
        if exc.status_code == 401:
            raise AppError(
                401, ErrorCode.PASS_LOGIN_REQUIRED, "login required to use passes"
            ) from exc
        raise


async def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise AppError(403, ErrorCode.AUTH_FORBIDDEN, "admin access required")
    return user
