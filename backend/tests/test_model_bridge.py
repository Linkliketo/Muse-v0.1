"""Unit tests for the M2 ModelBridgeClient (httpx MockTransport)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services.model_bridge import ModelBridgeClient


def _settings() -> Settings:
    return Settings(
        muse_env="test",
        model_bridge_base_url="http://bridge.test",
        model_asr_base_url="",
        jwt_secret_key="test-only-key",
        pass_encryption_key="test-only-pass-key",
        bootstrap_admin_email="",
        bootstrap_admin_password="",
        email_sender="stub",
    )


async def test_bridge_create_session_and_turn_success() -> None:
    seen: list[tuple[str, str, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read()
        seen.append((request.method, request.url.path, body))
        if request.url.path == "/v1/sessions":
            return httpx.Response(200, json={"session_id": "s1", "worker_session_id": "ws-1", "status": "ready"})
        if request.url.path == "/v1/sessions/ws-1/turn-mp4":
            return httpx.Response(
                200,
                json={
                    "reply_text": "你好",
                    "audio_base64": base64.b64encode(b"RIFFwav").decode(),
                    "audio_mime_type": "audio/wav",
                    "video_base64": base64.b64encode(b"\x00\x00\x00\x18ftypmp42").decode(),
                    "video_mime_type": "video/mp4",
                    "duration_ms": 1234,
                    "latency_ms": 99,
                },
            )
        return httpx.Response(404, json={"code": "RESOURCE_NOT_FOUND", "message": "no"})

    client = ModelBridgeClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        # trust_env must be disabled so proxies never capture loopback/tunnel calls.
        assert client._client._trust_env is False
        worker_id = await client.create_session(
            session_id="s1",
            persona_profile_id="p1",
            locale="zh-CN",
            portrait_bytes=b"\x89PNG\r\n\x1a\nx",
            portrait_filename="portrait.png",
            portrait_mime="image/png",
            ref_audio_bytes=b"RIFFwav",
            ref_audio_filename="ref.wav",
            ref_audio_mime="audio/wav",
        )
        assert worker_id == "ws-1"
        assert seen[0][0] == "POST" and seen[0][1] == "/v1/sessions"
        assert b'name="session_id"' in seen[0][2]
        assert b'name="portrait_file"' in seen[0][2]
        assert b'name="ref_audio_file"' in seen[0][2]

        result = await client.turn_mp4(
            "ws-1",
            audio_bytes=b"RIFFwav",
            audio_filename="chat.wav",
            audio_mime="audio/wav",
            turn_id="t1",
        )
        assert result.reply_text == "你好"
        assert result.audio_bytes == b"RIFFwav"
        assert result.audio_mime_type == "audio/wav"
        assert result.video_bytes == b"\x00\x00\x00\x18ftypmp42"
        assert result.video_mime_type == "video/mp4"
        assert result.duration_ms == 1234
        assert result.latency_ms == 99
        assert b'name="audio_file"' in seen[1][2]
    finally:
        await client.aclose()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503, json={"code": "MODEL_UNAVAILABLE", "message": "not ready"}),
        httpx.Response(500, json={"code": "INTERNAL_ERROR", "message": "boom"}),
        httpx.Response(400, json={"code": "VALIDATION_ERROR", "message": "bad"}),
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"worker_session_id": ""}),
    ],
)
async def test_bridge_create_session_maps_errors_to_503(response: httpx.Response) -> None:
    client = ModelBridgeClient(
        _settings(), transport=httpx.MockTransport(lambda request: response)
    )
    try:
        with pytest.raises(AppError) as exc_info:
            await client.create_session(
                session_id="s1",
                persona_profile_id="p1",
                locale="zh-CN",
                portrait_bytes=b"\x89PNG\r\n\x1a\n",
                portrait_filename="p.png",
                portrait_mime="image/png",
                ref_audio_bytes=b"RIFFwav",
                ref_audio_filename="a.wav",
                ref_audio_mime="audio/wav",
            )
        assert exc_info.value.status_code == 503
        assert exc_info.value.code == "MODEL_UNAVAILABLE"
    finally:
        await client.aclose()


async def test_bridge_turn_invalid_base64_or_mime_maps_to_503() -> None:
    payloads = [
        {"reply_text": "x", "audio_base64": "!!!", "audio_mime_type": "audio/wav", "video_base64": "AAAA", "video_mime_type": "video/mp4", "duration_ms": 1},
        {"reply_text": "x", "audio_base64": base64.b64encode(b"w").decode(), "audio_mime_type": "audio/wav", "video_base64": base64.b64encode(b"v").decode(), "video_mime_type": "text/html", "duration_ms": 1},
        {"reply_text": "x", "audio_base64": base64.b64encode(b"w").decode(), "audio_mime_type": "audio/wav", "video_base64": base64.b64encode(b"v").decode(), "video_mime_type": "video/mp4", "duration_ms": -5},
    ]
    for payload in payloads:
        client = ModelBridgeClient(
            _settings(),
            transport=httpx.MockTransport(
                lambda request, p=payload: httpx.Response(200, json=p)
            ),
        )
        try:
            with pytest.raises(AppError) as exc_info:
                await client.turn_mp4(
                    "ws-1",
                    audio_bytes=b"a",
                    audio_filename="a.wav",
                    audio_mime="audio/wav",
                    turn_id="t1",
                )
            assert exc_info.value.status_code == 503
            assert exc_info.value.code == "MODEL_UNAVAILABLE"
        finally:
            await client.aclose()


async def test_bridge_connection_error_maps_to_503() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = ModelBridgeClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(AppError) as exc_info:
            await client.turn_mp4(
                "ws-1",
                audio_bytes=b"a",
                audio_filename="a.wav",
                audio_mime="audio/wav",
                turn_id="t1",
            )
        assert exc_info.value.status_code == 503
        assert exc_info.value.code == "MODEL_UNAVAILABLE"
        # best-effort close never raises
        await client.close_session("ws-1")
    finally:
        await client.aclose()


async def test_bridge_queue_busy_preserved_and_ws_base_derivation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"code": "QUEUE_BUSY", "message": "busy"})

    client = ModelBridgeClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        assert client._ws_base == "ws://bridge.test"
        with pytest.raises(AppError) as exc_info:
            await client.create_session(
                session_id="s1",
                persona_profile_id="p1",
                locale="zh-CN",
                portrait_bytes=b"\x89PNG\r\n\x1a\n",
                portrait_filename="p.png",
                portrait_mime="image/png",
                ref_audio_bytes=b"RIFFwav",
                ref_audio_filename="a.wav",
                ref_audio_mime="audio/wav",
            )
        assert exc_info.value.status_code == 503
        assert exc_info.value.code == "QUEUE_BUSY"
    finally:
        await client.aclose()

    https_settings = Settings(
        muse_env="test",
        model_bridge_base_url="https://bridge.example",
        model_asr_base_url="",
        jwt_secret_key="test-only-key",
        pass_encryption_key="test-only-pass-key",
        bootstrap_admin_email="",
        bootstrap_admin_password="",
        email_sender="stub",
    )
    client2 = ModelBridgeClient(https_settings)
    try:
        assert client2._ws_base == "wss://bridge.example"
    finally:
        await client2.aclose()
