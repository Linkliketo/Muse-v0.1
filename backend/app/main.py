"""FastAPI application entrypoint for Muse-v0.1 backend."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.realtime_ws import router as realtime_ws_router
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import (
    TRACE_ID_HEADER,
    AppError,
    ErrorCode,
    app_error_handler,
    error_response,
    get_trace_id,
    new_trace_id,
    set_trace_id,
)
from app.resources import AppResources
from app.services.bootstrap_service import ensure_bootstrap_admin
from app.services.consent_asr import HttpConsentAsrClient
from app.services.email_service import build_email_sender
from app.services.model_bridge import ModelBridgeClient
from app.services.storage import StorageService

logger = logging.getLogger(__name__)

API_V1_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = resolved_settings
        app.state.resources = AppResources(resolved_settings)
        app.state.storage = StorageService(
            resolved_settings.upload_dir, resolved_settings.output_dir
        )
        consent_verifier = HttpConsentAsrClient(
            resolved_settings.effective_model_asr_base_url,
            resolved_settings.consent_asr_timeout_seconds,
        )
        app.state.consent_verifier = consent_verifier
        model_bridge = ModelBridgeClient(resolved_settings)
        app.state.model_bridge = model_bridge
        app.state.email_sender = build_email_sender(resolved_settings)
        # Startup bootstrap admin (idempotent; invalid/missing config or DB down
        # only logs a warning and never blocks the API from starting).
        try:
            async with asyncio.timeout(8):
                async with app.state.resources.session_factory() as bootstrap_session:
                    await ensure_bootstrap_admin(bootstrap_session, resolved_settings)
        except Exception as exc:  # noqa: BLE001
            logger.warning("bootstrap admin step skipped: %s", type(exc).__name__)
        try:
            yield
        finally:
            cleanup_tasks = list(getattr(app.state, "realtime_cleanup_tasks", set()))
            if cleanup_tasks:
                done, pending = await asyncio.wait(cleanup_tasks, timeout=3.0)
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if not task.cancelled() and task.exception() is not None:
                        logger.warning(
                            "realtime cleanup task failed on shutdown: %s",
                            type(task.exception()).__name__,
                        )
            await app.state.resources.close()
            await consent_verifier.aclose()
            await model_bridge.aclose()

    app = FastAPI(
        title="Muse-v0.1 Backend API",
        version=resolved_settings.app_version,
        description="Sentiluna Muse v0.1 control-plane backend (non-commercial research preview).",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[TRACE_ID_HEADER],
    )

    @app.middleware("http")
    async def trace_id_middleware(request: Request, call_next):
        trace_id = request.headers.get(TRACE_ID_HEADER) or new_trace_id()
        trace_id = trace_id[:64]
        set_trace_id(trace_id)
        response = await call_next(request)
        response.headers[TRACE_ID_HEADER] = trace_id
        return response

    app.add_exception_handler(AppError, app_error_handler)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_request: Request, exc: StarletteHTTPException):
        code_by_status = {
            401: ErrorCode.AUTH_REQUIRED,
            403: ErrorCode.AUTH_FORBIDDEN,
            404: ErrorCode.RESOURCE_NOT_FOUND,
            429: ErrorCode.AUTH_RATE_LIMITED,
        }
        code = code_by_status.get(exc.status_code, ErrorCode.VALIDATION_ERROR)
        message = exc.detail if isinstance(exc.detail, str) else "request failed"
        response = error_response(exc.status_code, code, message)
        if exc.headers:
            for key, value in exc.headers.items():
                response.headers[key] = value
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", ()))
        detail = first.get("msg", "invalid request")
        message = f"{location}: {detail}" if location else detail
        return error_response(422, ErrorCode.VALIDATION_ERROR, message)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("unhandled error trace_id=%s", get_trace_id())
        return error_response(500, ErrorCode.INTERNAL_ERROR, "internal server error")

    app.include_router(api_router, prefix=API_V1_PREFIX)
    app.include_router(realtime_ws_router)
    return app


app = create_app()
