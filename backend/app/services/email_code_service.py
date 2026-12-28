"""4-digit email verification codes (HMAC-hashed in Redis-C, fail-closed, atomic one-time)."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets

import redis.asyncio as aioredis

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.schemas.auth import EmailCodeSentResponse
from app.services.email_service import EmailSender, build_verification_email

logger = logging.getLogger(__name__)
CODE_PURPOSES = ("register", "password_reset")


def _normalized(email: str) -> str:
    return email.strip().lower()


def _code_hmac(settings: Settings, purpose: str, email: str, code: str) -> str:
    secret = settings.jwt_secret_key
    if not secret:
        raise RuntimeError("server secret is not configured")
    message = f"{purpose}:{_normalized(email)}:{code}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _code_key(purpose: str, email: str) -> str:
    return f"email_code:code:{purpose}:{_normalized(email)}"


def _attempts_key(purpose: str, email: str) -> str:
    return f"email_code:attempts:{purpose}:{_normalized(email)}"


def _cooldown_key(purpose: str, email: str) -> str:
    return f"email_code:cooldown:{purpose}:{_normalized(email)}"


def _hourly_key(purpose: str, email: str) -> str:
    return f"email_code:hourly:{purpose}:{_normalized(email)}"


def _ip_key(ip: str) -> str:
    return f"email_code:ip:{ip or 'unknown'}"


def _rate_limited(retry_after: int) -> AppError:
    return AppError(
        429,
        ErrorCode.AUTH_RATE_LIMITED,
        "too many verification code requests, please try again later",
        headers={"Retry-After": str(max(1, retry_after))},
    )


def _service_unavailable() -> AppError:
    return AppError(503, ErrorCode.EMAIL_SEND_FAILED, "verification service temporarily unavailable")


async def _check_send_limits(
    redis_cache: aioredis.Redis, settings: Settings, *, purpose: str, email: str, ip: str | None
) -> tuple[str | None, str | None, str | None]:
    """Apply cooldown/hourly/per-IP limits; returns keys for retry cleanup."""
    cooldown_seconds = int(settings.email_code_send_cooldown_seconds)
    cooldown_key = None
    if cooldown_seconds > 0:
        cooldown_key = _cooldown_key(purpose, email)
        count = await redis_cache.incr(cooldown_key)
        if count == 1:
            await redis_cache.expire(cooldown_key, cooldown_seconds)
        else:
            ttl = await redis_cache.ttl(cooldown_key)
            raise _rate_limited(int(ttl) if isinstance(ttl, int) and ttl > 0 else cooldown_seconds)

    hourly_key = _hourly_key(purpose, email)
    hourly = await redis_cache.incr(hourly_key)
    if hourly == 1:
        await redis_cache.expire(hourly_key, 3600)
    if hourly > int(settings.email_code_hourly_limit):
        ttl = await redis_cache.ttl(hourly_key)
        raise _rate_limited(int(ttl) if isinstance(ttl, int) and ttl > 0 else 3600)

    ip_key = _ip_key(ip or "unknown")
    ip_count = await redis_cache.incr(ip_key)
    if ip_count == 1:
        await redis_cache.expire(ip_key, 3600)
    if ip_count > int(settings.email_code_ip_limit_per_hour):
        ttl = await redis_cache.ttl(ip_key)
        raise _rate_limited(int(ttl) if isinstance(ttl, int) and ttl > 0 else 3600)
    return cooldown_key, hourly_key, ip_key


async def send_email_code(
    redis_cache: aioredis.Redis,
    settings: Settings,
    sender: EmailSender,
    *,
    email: str,
    purpose: str,
    ip: str | None,
) -> EmailCodeSentResponse:
    if purpose not in CODE_PURPOSES:
        raise AppError(400, ErrorCode.VALIDATION_ERROR, "invalid verification code purpose")
    normalized = _normalized(email)
    # Anti-enumeration: always send the code regardless of whether the email is
    # registered; SMTP failure therefore yields the same 503 for every address.
    try:
        cooldown_key, _hourly_key, _ip_key_value = await _check_send_limits(
            redis_cache, settings, purpose=purpose, email=normalized, ip=ip
        )
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("email code limit check failed (redis error: %s)", type(exc).__name__)
        raise _service_unavailable() from exc

    code = str(1000 + secrets.randbelow(9000))
    code_key = _code_key(purpose, normalized)
    attempts_key = _attempts_key(purpose, normalized)
    try:
        await redis_cache.set(
            code_key,
            _code_hmac(settings, purpose, normalized, code),
            ex=int(settings.email_code_ttl_seconds),
        )
        await redis_cache.delete(attempts_key)
    except Exception as exc:  # noqa: BLE001
        logger.warning("email code store failed (redis error: %s)", type(exc).__name__)
        raise _service_unavailable() from exc

    subject, body, html_body = build_verification_email(code=code, purpose=purpose)
    try:
        await sender.send(
            to=normalized, subject=subject, body=body, html_body=html_body
        )
    except Exception as exc:  # noqa: BLE001 - never leak sender details
        logger.warning("verification email send failed: %s", type(exc).__name__)
        try:
            await redis_cache.delete(code_key)
            if cooldown_key:
                await redis_cache.delete(cooldown_key)
        except Exception:  # noqa: BLE001
            pass
        raise AppError(
            503, ErrorCode.EMAIL_SEND_FAILED, "email delivery failed, please try again later"
        ) from exc

    return EmailCodeSentResponse(
        is_sent=True, expires_in_seconds=int(settings.email_code_ttl_seconds)
    )


async def consume_email_code(
    redis_cache: aioredis.Redis,
    settings: Settings,
    *,
    email: str,
    purpose: str,
    code: str,
) -> None:
    """Verify and consume a code (single-use, max attempts, fail-closed)."""
    normalized = _normalized(email)
    code_key = _code_key(purpose, normalized)
    attempts_key = _attempts_key(purpose, normalized)
    try:
        stored = await redis_cache.get(code_key)
        if stored is None:
            raise AppError(
                400, ErrorCode.AUTH_CODE_EXPIRED, "verification code is expired or was not sent"
            )
        provided = _code_hmac(settings, purpose, normalized, code)
        if not hmac.compare_digest(str(stored), provided):
            attempts = await redis_cache.incr(attempts_key)
            if attempts == 1:
                await redis_cache.expire(attempts_key, int(settings.email_code_ttl_seconds))
            if attempts >= int(settings.email_code_max_attempts):
                await redis_cache.delete(code_key)
                await redis_cache.delete(attempts_key)
            raise AppError(400, ErrorCode.AUTH_CODE_INVALID, "verification code is invalid")
        # Only the caller whose DEL returns 1 wins -> atomic single-use under concurrency.
        deleted = await redis_cache.delete(code_key)
        if deleted != 1:
            raise AppError(400, ErrorCode.AUTH_CODE_INVALID, "verification code is invalid")
        await redis_cache.delete(attempts_key)
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - fail closed on Redis errors
        logger.warning("email code verification failed (redis error: %s)", type(exc).__name__)
        raise AppError(
            503, ErrorCode.INTERNAL_ERROR, "verification service temporarily unavailable"
        ) from exc
