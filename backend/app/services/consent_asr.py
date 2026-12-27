"""Pluggable consent ASR client (calls Muse-model bridge POST /v1/verify-consent).

Contract: contracts/internal-model-api.md. Tests inject a stub via dependency
override so no real ASR model is required in unit/API tests.
"""

from __future__ import annotations

from typing import Protocol

import httpx

from app.core.errors import AppError, ErrorCode


class ConsentAsrClient(Protocol):
    async def transcribe(
        self,
        *,
        audio: bytes,
        filename: str,
        content_type: str,
        challenge_text: str,
        language: str = "zh",
    ) -> str: ...


class HttpConsentAsrClient:
    def __init__(self, base_url: str, timeout_seconds: float) -> None:
        # trust_env=False: never route loopback 127.0.0.1:18091 through HTTP_PROXY.
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            trust_env=False,
        )

    async def transcribe(
        self,
        *,
        audio: bytes,
        filename: str,
        content_type: str,
        challenge_text: str,
        language: str = "zh",
    ) -> str:
        try:
            response = await self._client.post(
                "/v1/verify-consent",
                files={"audio": (filename, audio, content_type)},
                data={"challenge_text": challenge_text, "language": language},
            )
        except httpx.HTTPError as exc:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "consent ASR service unavailable") from exc

        if response.status_code == 503:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "consent ASR service is not ready")
        if response.status_code >= 400:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "consent ASR service returned an error")

        try:
            payload = response.json()
        except ValueError as exc:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "consent ASR returned invalid JSON") from exc
        transcript = payload.get("transcript") if isinstance(payload, dict) else None
        if not isinstance(transcript, str):
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "consent ASR response missing transcript")
        return transcript

    async def aclose(self) -> None:
        await self._client.aclose()
