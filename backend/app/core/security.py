"""Password hashing (Argon2), JWT tokens and client IP helpers."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

_password_hasher = PasswordHasher()

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


def _require_secret(settings: Settings) -> str:
    if not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured")
    return settings.jwt_secret_key


async def hash_password(password: str) -> str:
    # Argon2 is CPU-bound; keep it off the asyncio event loop.
    return await asyncio.to_thread(_password_hasher.hash, password)


async def verify_password(password_hash: str, password: str) -> bool:
    def _verify() -> bool:
        try:
            return _password_hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    return await asyncio.to_thread(_verify)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def refresh_token_matches(token: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_refresh_token(token), stored_hash)


def _encode(payload: dict[str, Any], secret: str, algorithm: str) -> str:
    return jwt.encode(payload, secret, algorithm=algorithm)


def create_access_token(user_id: str, role: str, settings: Settings) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires_in_seconds = settings.jwt_access_token_expire_minutes * 60
    payload = {
        "sub": user_id,
        "type": ACCESS_TOKEN_TYPE,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in_seconds)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return _encode(payload, _require_secret(settings), settings.jwt_algorithm), expires_in_seconds


def create_refresh_token(
    user_id: str,
    auth_session_id: str,
    settings: Settings,
    expires_at: datetime,
) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires_in_seconds = settings.jwt_refresh_token_expire_days * 86400
    expires_utc = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
    payload = {
        "sub": user_id,
        "type": REFRESH_TOKEN_TYPE,
        "sid": auth_session_id,
        "iat": int(now.timestamp()),
        "exp": int(expires_utc.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return _encode(payload, _require_secret(settings), settings.jwt_algorithm), expires_in_seconds


def decode_token(token: str, expected_type: str, settings: Settings) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            _require_secret(settings),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "type", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, ErrorCode.AUTH_TOKEN_EXPIRED, "token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid token") from exc

    if payload.get("type") != expected_type:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid token type")
    return payload


def get_client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP following PRD §14.1 trusted-proxy rules.

    Only trust X-Forwarded-For when the direct peer is in TRUSTED_PROXY_IPS;
    otherwise use the direct peer address (never blindly trust client headers).
    """
    peer = request.client.host if request.client else "unknown"
    trusted = set(settings.trusted_proxies)
    if peer in trusted:
        forwarded = request.headers.get("x-forwarded-for", "")
        chain = [part.strip() for part in forwarded.split(",") if part.strip()]
        for candidate in reversed(chain):
            if candidate not in trusted:
                return candidate
    return peer
