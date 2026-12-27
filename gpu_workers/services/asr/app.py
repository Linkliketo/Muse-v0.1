"""FastAPI app for M1 CPU consent ASR service (127.0.0.1:18091)."""
from __future__ import annotations

import base64
import binascii
import json
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from .config import AsrSettings, load_settings
from .engine import AudioDecodeError, ConsentAsrEngine

SERVICE_VERSION = "0.1.0"
logger = logging.getLogger("muse.consent_asr")


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    # Error shape per contracts/internal-model-api.md: {"code": "...", "message": "..."}
    return JSONResponse(status_code=status_code, content={"code": code, "message": message})


def _parse_threshold(raw: object) -> float | None:
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError("threshold must be a number between 0 and 1") from exc
    if not 0.0 <= value <= 1.0:
        raise ValueError("threshold must be between 0 and 1")
    return value


def create_app(
    settings: AsrSettings | None = None,
    engine: ConsentAsrEngine | None = None,
    auto_load: bool = True,
) -> FastAPI:
    app_settings = settings or load_settings()
    asr_engine = engine or ConsentAsrEngine(app_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if auto_load and not asr_engine.ready:
            def _load() -> None:
                try:
                    asr_engine.load()
                    logger.info("consent ASR model loaded: %s", app_settings.model_dir)
                except Exception:
                    logger.exception("consent ASR model failed to load")

            threading.Thread(target=_load, name="consent-asr-loader", daemon=True).start()
        yield

    app = FastAPI(
        title="Muse-v0.1 Consent ASR Service",
        version=SERVICE_VERSION,
        lifespan=lifespan,
    )
    app.state.settings = app_settings
    app.state.engine = asr_engine

    def _health_payload() -> dict:
        payload = asr_engine.status()
        payload["service_version"] = SERVICE_VERSION
        return payload

    @app.get("/health/ready")
    async def health_ready() -> JSONResponse:
        payload = _health_payload()
        return JSONResponse(status_code=200 if asr_engine.ready else 503, content=payload)

    @app.get("/health")
    async def health() -> JSONResponse:
        return await health_ready()

    @app.post("/v1/verify-consent")
    async def verify_consent(request: Request) -> JSONResponse:
        if not asr_engine.ready:
            return _error(503, "MODEL_UNAVAILABLE", "consent ASR model is not ready yet")

        content_type = (request.headers.get("content-type") or "").lower()
        audio_bytes: bytes | None = None
        filename: str | None = None
        challenge_text = ""
        language: str | None = None
        threshold_raw: object = None

        try:
            if content_type.startswith("multipart/form-data"):
                form = await request.form()
                challenge_text = str(form.get("challenge_text") or "")
                language = str(form.get("language") or "") or None
                threshold_raw = form.get("threshold")
                upload = form.get("audio") or form.get("file")
                if upload is None or not hasattr(upload, "read"):
                    return _error(400, "VALIDATION_ERROR", "multipart field 'audio' is required")
                filename = getattr(upload, "filename", None)
                limit = app_settings.max_audio_bytes
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > limit:
                        return _error(413, "FILE_TOO_LARGE", f"audio exceeds {app_settings.max_audio_mb} MB limit")
                    chunks.append(chunk)
                audio_bytes = b"".join(chunks)
            elif content_type.startswith("application/json"):
                try:
                    body = await request.json()
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return _error(400, "VALIDATION_ERROR", "request body is not valid JSON")
                if not isinstance(body, dict):
                    return _error(400, "VALIDATION_ERROR", "JSON body must be an object")
                challenge_text = str(body.get("challenge_text") or "")
                language = str(body.get("language") or "") or None
                threshold_raw = body.get("threshold")
                filename = body.get("filename")
                if not filename and body.get("audio_format"):
                    filename = f"audio.{str(body.get('audio_format')).lstrip('.')}"
                raw_b64 = body.get("audio_base64")
                if not isinstance(raw_b64, str) or not raw_b64.strip():
                    return _error(400, "VALIDATION_ERROR", "JSON field 'audio_base64' is required")
                raw_b64 = raw_b64.strip()
                if raw_b64.startswith("data:") and "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                max_b64_len = int(app_settings.max_audio_bytes * 4 / 3) + 16
                if len(raw_b64) > max_b64_len:
                    return _error(413, "FILE_TOO_LARGE", f"audio exceeds {app_settings.max_audio_mb} MB limit")
                try:
                    audio_bytes = base64.b64decode(raw_b64, validate=True)
                except (binascii.Error, ValueError):
                    return _error(400, "VALIDATION_ERROR", "audio_base64 is not valid base64")
            else:
                return _error(400, "VALIDATION_ERROR", "use multipart/form-data or application/json")
        except ValueError:
            return _error(400, "VALIDATION_ERROR", "invalid form or JSON body")

        if not challenge_text.strip():
            return _error(400, "VALIDATION_ERROR", "challenge_text is required")
        if not audio_bytes:
            return _error(400, "VALIDATION_ERROR", "audio payload is empty")
        if len(audio_bytes) > app_settings.max_audio_bytes:
            return _error(413, "FILE_TOO_LARGE", f"audio exceeds {app_settings.max_audio_mb} MB limit")
        try:
            threshold = _parse_threshold(threshold_raw)
        except ValueError as exc:
            return _error(400, "VALIDATION_ERROR", str(exc))

        try:
            result = await run_in_threadpool(
                asr_engine.verify,
                audio_bytes,
                challenge_text,
                filename,
                language,
                threshold,
            )
        except AudioDecodeError as exc:
            return _error(400, "VALIDATION_ERROR", str(exc))
        except RuntimeError as exc:
            return _error(503, "MODEL_UNAVAILABLE", str(exc))
        except Exception:
            logger.exception("verify-consent failed")
            return _error(500, "INTERNAL_ERROR", "internal ASR error")

        result["challenge_text"] = challenge_text
        return JSONResponse(status_code=200, content=result)

    return app


app = create_app()
