"""Unified response envelope, trace ids and error-code registry.

Error codes follow the contract domain prefixes (AUTH_/PASS_/MODEL_/QUEUE_/
CONSENT_/...) instead of a generic CODE_ prefix (PRD Ch15.1).
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

TRACE_ID_HEADER = "X-Request-ID"
_trace_id_var: ContextVar[str | None] = ContextVar("trace_id", default=None)


class ErrorCode:
    OK = "OK"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"

    AUTH_REQUIRED = "AUTH_REQUIRED"
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    AUTH_EMAIL_TAKEN = "AUTH_EMAIL_TAKEN"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_FORBIDDEN = "AUTH_FORBIDDEN"
    AUTH_RATE_LIMITED = "AUTH_RATE_LIMITED"
    AUTH_CODE_INVALID = "AUTH_CODE_INVALID"
    AUTH_CODE_EXPIRED = "AUTH_CODE_EXPIRED"
    EMAIL_SEND_FAILED = "EMAIL_SEND_FAILED"

    CONSENT_NOT_VERIFIED = "CONSENT_NOT_VERIFIED"
    CONSENT_CHALLENGE_INVALID = "CONSENT_CHALLENGE_INVALID"
    CONSENT_VERIFICATION_FAILED = "CONSENT_VERIFICATION_FAILED"

    MODEL_NOT_FOUND = "MODEL_NOT_FOUND"
    MODEL_NOT_AVAILABLE = "MODEL_NOT_AVAILABLE"
    MODEL_UNSUPPORTED_MODE = "MODEL_UNSUPPORTED_MODE"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"

    PASS_LOGIN_REQUIRED = "PASS_LOGIN_REQUIRED"
    PASS_REQUIRED = "PASS_REQUIRED"
    PASS_NOT_FOUND = "PASS_NOT_FOUND"
    PASS_EXPIRED = "PASS_EXPIRED"
    PASS_ALREADY_REDEEMED = "PASS_ALREADY_REDEEMED"
    PASS_EXHAUSTED = "PASS_EXHAUSTED"
    PASS_REVOKED = "PASS_REVOKED"
    PASS_APPLICATION_PENDING = "PASS_APPLICATION_PENDING"
    PASS_APPLICATION_NOT_PENDING = "PASS_APPLICATION_NOT_PENDING"
    PASS_GRANT_UNAVAILABLE = "PASS_GRANT_UNAVAILABLE"
    ENTITLEMENT_REQUIRED = "ENTITLEMENT_REQUIRED"
    ENTITLEMENT_EXPIRED = "ENTITLEMENT_EXPIRED"

    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    QUEUE_BUSY = "QUEUE_BUSY"
    QUEUE_FULL = "QUEUE_FULL"
    QUEUE_TIMEOUT = "QUEUE_TIMEOUT"

    FILE_INVALID_TYPE = "FILE_INVALID_TYPE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"


def new_trace_id() -> str:
    return uuid.uuid4().hex


def set_trace_id(trace_id: str) -> None:
    _trace_id_var.set(trace_id)


def get_trace_id() -> str:
    trace_id = _trace_id_var.get()
    if not trace_id:
        trace_id = new_trace_id()
        _trace_id_var.set(trace_id)
    return trace_id


def envelope(
    data: Any = None,
    *,
    code: str = ErrorCode.OK,
    message: str = "",
    trace_id: str | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "data": data,
        "trace_id": trace_id or get_trace_id(),
    }


def error_response(
    status_code: int,
    code: str,
    message: str,
    trace_id: str | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=envelope(None, code=code, message=message, trace_id=trace_id),
    )


class AppError(Exception):
    """Business error carrying an HTTP status and a domain-prefixed error code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}


async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    response = error_response(exc.status_code, exc.code, exc.message)
    for key, value in exc.headers.items():
        response.headers[key] = value
    return response
