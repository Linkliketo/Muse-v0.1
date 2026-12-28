"""HTTP client for Muse-model session bridge (M2 turn-mp4 chain).

Contract: contracts/internal-model-api.md §4 (v0.2-M2). All calls use
httpx.AsyncClient with trust_env=False so loopback/tunnel requests never go
through HTTP_PROXY. Failures are mapped to 503 MODEL_UNAVAILABLE gracefully.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import ConnectionClosed

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

ALLOWED_AUDIO_MIME = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg",
}


@dataclass
class BridgeTurnResult:
    reply_text: str
    audio_bytes: bytes
    audio_mime_type: str
    video_bytes: bytes
    video_mime_type: str
    duration_ms: int
    latency_ms: int | None = None


def _unavailable(message: str = "model service unavailable") -> AppError:
    return AppError(503, ErrorCode.MODEL_UNAVAILABLE, message)


class BridgeStreamClosed(Exception):
    """Raised when the internal bridge WebSocket closes unexpectedly."""


class BridgeStream(Protocol):
    async def send_text(self, text: str) -> None: ...

    async def send_bytes(self, data: bytes) -> None: ...

    async def recv(self) -> str | bytes: ...

    async def close(self) -> None: ...


class WebsocketBridgeStream:
    def __init__(self, ws: Any) -> None:
        self._ws = ws

    async def send_text(self, text: str) -> None:
        try:
            await self._ws.send(text)
        except ConnectionClosed as exc:
            raise BridgeStreamClosed() from exc

    async def send_bytes(self, data: bytes) -> None:
        try:
            await self._ws.send(data)
        except ConnectionClosed as exc:
            raise BridgeStreamClosed() from exc

    async def recv(self) -> str | bytes:
        try:
            return await self._ws.recv()
        except ConnectionClosed as exc:
            raise BridgeStreamClosed() from exc

    async def close(self) -> None:
        try:
            await self._ws.close()
        except Exception:  # noqa: BLE001 - best effort
            pass


class ModelBridgeClient:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._connect_timeout = max(0.5, float(settings.model_connect_timeout_seconds))
        self._session_timeout = max(1.0, float(settings.model_session_timeout_seconds))
        self._turn_timeout = max(1.0, float(settings.model_turn_timeout_seconds))
        timeout = httpx.Timeout(
            connect=self._connect_timeout,
            read=self._turn_timeout,
            write=30.0,
            pool=self._connect_timeout,
        )
        bridge_base = settings.model_bridge_base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=bridge_base,
            timeout=timeout,
            trust_env=False,
            transport=transport,
        )
        if bridge_base.startswith("https://"):
            self._ws_base = "wss://" + bridge_base[len("https://") :]
        else:
            self._ws_base = "ws://" + bridge_base[len("http://") :] if bridge_base.startswith("http://") else bridge_base

    async def aclose(self) -> None:
        await self._client.aclose()

    async def open_stream(self, worker_session_id: str) -> BridgeStream:
        url = f"{self._ws_base}/v1/sessions/{worker_session_id}/stream"
        try:
            async with asyncio.timeout(self._connect_timeout):
                ws = await ws_connect(
                    url,
                    open_timeout=self._connect_timeout,
                    close_timeout=2,
                    max_size=4 * 1024 * 1024,
                    ping_interval=None,
                )
        except Exception as exc:  # noqa: BLE001 - map all connect failures to 503
            logger.warning(
                "model bridge ws connect failed: %s", type(exc).__name__
            )
            raise _unavailable() from exc
        return WebsocketBridgeStream(ws)

    async def _post(self, path: str, *, timeout: float, **kwargs) -> httpx.Response:
        try:
            async with asyncio.timeout(timeout):
                return await self._client.post(path, **kwargs)
        except (httpx.HTTPError, TimeoutError) as exc:
            logger.warning("model bridge request failed path=%s: %s", path, type(exc).__name__)
            raise _unavailable() from exc

    @staticmethod
    def _check_status(response: httpx.Response) -> None:
        if response.status_code in (200, 201):
            return
        code = None
        try:
            payload = response.json()
            if isinstance(payload, dict):
                code = payload.get("code")
        except Exception:  # noqa: BLE001
            code = None
        if response.status_code == 503 and code == "QUEUE_BUSY":
            raise AppError(503, ErrorCode.QUEUE_BUSY, "model service is busy, please retry later")
        logger.warning(
            "model bridge returned status=%s path=%s", response.status_code, response.request.url.path
        )
        raise _unavailable()

    async def create_session(
        self,
        *,
        session_id: str,
        persona_profile_id: str,
        locale: str,
        portrait_bytes: bytes,
        portrait_filename: str,
        portrait_mime: str,
        ref_audio_bytes: bytes,
        ref_audio_filename: str,
        ref_audio_mime: str,
    ) -> str:
        response = await self._post(
            "/v1/sessions",
            timeout=self._session_timeout,
            data={
                "session_id": session_id,
                "persona_profile_id": persona_profile_id,
                "locale": locale,
                "interaction_mode": "voice_direct",
            },
            files={
                "portrait_file": (portrait_filename, portrait_bytes, portrait_mime),
                "ref_audio_file": (ref_audio_filename, ref_audio_bytes, ref_audio_mime),
            },
        )
        self._check_status(response)
        try:
            payload = response.json()
            worker_session_id = payload.get("worker_session_id") if isinstance(payload, dict) else None
            if not isinstance(worker_session_id, str) or not worker_session_id:
                raise ValueError("missing worker_session_id")
            return worker_session_id
        except Exception as exc:  # noqa: BLE001 - malformed bridge payload
            logger.warning("model bridge create_session invalid response: %s", type(exc).__name__)
            raise _unavailable() from exc

    async def turn_mp4(
        self,
        worker_session_id: str,
        *,
        audio_bytes: bytes,
        audio_filename: str,
        audio_mime: str,
        turn_id: str,
    ) -> BridgeTurnResult:
        response = await self._post(
            f"/v1/sessions/{worker_session_id}/turn-mp4",
            timeout=self._turn_timeout,
            data={"turn_id": turn_id},
            files={"audio_file": (audio_filename, audio_bytes, audio_mime)},
        )
        self._check_status(response)
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("response must be an object")
            reply_text = payload.get("reply_text")
            audio_b64 = payload.get("audio_base64")
            video_b64 = payload.get("video_base64")
            audio_mime_type = payload.get("audio_mime_type")
            video_mime_type = payload.get("video_mime_type")
            duration_ms = payload.get("duration_ms")
            latency_ms = payload.get("latency_ms")
            if not isinstance(reply_text, str):
                raise ValueError("invalid reply_text")
            if not isinstance(audio_b64, str) or not isinstance(video_b64, str):
                raise ValueError("missing base64 media")
            if not isinstance(audio_mime_type, str) or not isinstance(video_mime_type, str):
                raise ValueError("missing mime types")
            if audio_mime_type not in ALLOWED_AUDIO_MIME or video_mime_type != "video/mp4":
                raise ValueError("unsupported media mime types")
            if not isinstance(duration_ms, int) or isinstance(duration_ms, bool) or duration_ms < 0:
                raise ValueError("invalid duration_ms")
            audio_bytes = base64.b64decode(audio_b64, validate=True)
            video_bytes = base64.b64decode(video_b64, validate=True)
            if not audio_bytes or not video_bytes:
                raise ValueError("empty media payload")
            return BridgeTurnResult(
                reply_text=reply_text,
                audio_bytes=audio_bytes,
                audio_mime_type=audio_mime_type,
                video_bytes=video_bytes,
                video_mime_type=video_mime_type,
                duration_ms=duration_ms,
                latency_ms=latency_ms if isinstance(latency_ms, int) else None,
            )
        except (ValueError, binascii.Error, TypeError) as exc:
            logger.warning("model bridge turn_mp4 invalid response: %s", type(exc).__name__)
            raise _unavailable() from exc

    async def close_session(self, worker_session_id: str) -> None:
        try:
            await self._client.delete(f"/v1/sessions/{worker_session_id}", timeout=self._connect_timeout)
        except Exception as exc:  # noqa: BLE001 - best effort cleanup
            logger.warning("model bridge close_session failed: %s", type(exc).__name__)
