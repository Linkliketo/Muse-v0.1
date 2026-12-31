"""M3 realtime public WebSocket handler tests (in-process fake bridge stream)."""

from __future__ import annotations

import asyncio
import json
import struct

import httpx
import pytest
from sqlalchemy import select

from app.api.v1.realtime_ws import realtime_session_ws
from app.core.config import Settings
from app.models.entities import QuotaUsageDaily, Session
from tests.conftest import StubConsentAsr
from tests.helpers import (
    WAV_BYTES,
    FakeBridgeStream,
    FakeModelBridgeClient,
    FakeRedis,
    RecordingEmailSender,
    create_profile,
    register_user,
    verify_profile_consent,
)


class FakeWebSocket:
    """Minimal Starlette WebSocket duck type for handler-level tests."""

    def __init__(self, app, query_params: dict[str, str] | None = None) -> None:
        self.app = app
        self.query_params = query_params or {}
        self._inbox: asyncio.Queue = asyncio.Queue()
        self.sent_texts: list[str] = []
        self.sent_bytes: list[bytes] = []
        self.close_codes: list[int] = []
        self.accepted = False
        self.closed = False
        self._closed_event = asyncio.Event()

    async def accept(self) -> None:
        self.accepted = True

    async def receive(self) -> dict:
        return await self._inbox.get()

    async def send_text(self, text: str) -> None:
        self.sent_texts.append(text)

    async def send_bytes(self, data: bytes) -> None:
        self.sent_bytes.append(bytes(data))

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        if self.closed:
            return
        self.close_codes.append(code)
        self.closed = True
        self._closed_event.set()

    async def push_text(self, obj: dict) -> None:
        await self._inbox.put(
            {"type": "websocket.receive", "text": json.dumps(obj, ensure_ascii=False)}
        )

    async def push_raw_text(self, text: str) -> None:
        await self._inbox.put({"type": "websocket.receive", "text": text})

    async def push_bytes(self, data: bytes) -> None:
        await self._inbox.put({"type": "websocket.receive", "bytes": data})

    async def disconnect(self) -> None:
        await self._inbox.put({"type": "websocket.disconnect", "code": 1000})

    def events(self) -> list[dict]:
        return [json.loads(t) for t in self.sent_texts]

    def event_types(self) -> list[str]:
        return [e.get("type") for e in self.events()]


async def _wait_until(predicate, timeout: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("condition not met before timeout")


async def _wait_closed(ws: FakeWebSocket, timeout: float = 3.0) -> None:
    await asyncio.wait_for(ws._closed_event.wait(), timeout=timeout)


async def _drain_cleanup(app, timeout: float = 3.0) -> None:
    tasks = list(getattr(app.state, "realtime_cleanup_tasks", set()))
    if tasks:
        await asyncio.wait_for(
            asyncio.gather(*tasks, return_exceptions=True), timeout=timeout
        )


def _frame(frame_type: int, ts: int, payload: bytes) -> bytes:
    return struct.pack(">B3xQ", frame_type, ts) + payload


def _pcm(payload: bytes = b"\x00" * 640, ts: int = 40) -> bytes:
    return _frame(0x01, ts, payload)


async def _start_session(
    api_client: httpx.AsyncClient,
    stub_asr: StubConsentAsr,
    email: str,
    delivery: str = "realtime_stream",
):
    headers, data = await register_user(api_client, email=email)
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])
    response = await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json={
            "persona_profile_id": profile["id"],
            "interaction_mode": "voice_direct",
            "delivery_type": delivery,
            "locale": "zh-CN",
        },
    )
    assert response.status_code == 201, response.text
    token = headers["Authorization"].split(" ", 1)[1]
    return headers, data, profile, response.json()["data"], token


async def _open_ws(app, token: str, session_id: str):
    ws = FakeWebSocket(app, {"token": token})
    task = asyncio.create_task(realtime_session_ws(ws, session_id))
    return ws, task


async def test_realtime_ws_full_stream_events_ping_interrupt_and_cleanup(
    api_client: httpx.AsyncClient,
    api_app,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile, session_data, token = await _start_session(
        api_client, stub_asr, "m3-full@example.com"
    )
    session_id = session_data["id"]
    worker_id = session_data["worker_session_id"]
    ws, task = await _open_ws(api_app, token, session_id)

    # First message must be session.start; server replies public session.ready.
    await ws.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_until(
        lambda: any(e.get("type") == "session.ready" for e in ws.events())
    )
    assert len(fake_bridge.streams) == 1
    stream: FakeBridgeStream = fake_bridge.streams[0]
    assert stream.worker_session_id == worker_id
    assert stream.sent_texts[0] == {"type": "session.start", "sample_rate": 16000}
    ready = next(e for e in ws.events() if e.get("type") == "session.ready")
    assert ready == {"type": "session.ready", "session_id": session_id}

    # Ping is answered locally, never forwarded to bridge.
    await ws.push_text({"type": "session.ping", "client_time_ms": 4321})
    await _wait_until(
        lambda: any(e.get("type") == "session.pong" for e in ws.events())
    )
    pong = next(e for e in ws.events() if e.get("type") == "session.pong")
    assert pong == {"type": "session.pong", "client_time_ms": 4321}
    assert all(t.get("type") != "session.ping" for t in stream.sent_texts)

    # Client 0x01 PCM frame is forwarded byte-for-byte to bridge.
    uplink = _pcm(b"\x11\x22" * 320, ts=20)
    await ws.push_bytes(uplink)
    await _wait_until(lambda: len(stream.sent_bytes) == 1)
    assert stream.sent_bytes[0] == uplink

    # Bridge reply: reply.start -> text_delta (filtered read-only caption) -> frames -> done.
    await stream.push_json({"type": "reply.start", "reply_id": "r1", "internal": "x"})
    await stream.push_json(
        {
            "type": "reply.text_delta",
            "reply_id": "r1",
            "delta": "你好",
            "is_final": False,
            "secret": "drop-me",
        }
    )
    await stream.push_json(
        {"type": "reply.text_delta", "reply_id": "r1", "delta": "！", "is_final": True}
    )
    pcm20 = _frame(0x02, 100, b"\x33\x44" * 320)
    jpeg = _frame(0x03, 100, b"\xff\xd8\xff\xe0" + b"J" * 100)
    await stream.push_bytes(pcm20)
    await stream.push_bytes(jpeg)
    await _wait_until(
        lambda: {"reply.start", "reply.text_delta"}.issubset(set(ws.event_types()))
        and len(ws.sent_bytes) == 2
    )
    # 0x02 / 0x03 forwarded unchanged (same 12-byte header + payload + timestamp).
    assert ws.sent_bytes == [pcm20, jpeg]
    events = ws.events()
    start_evt = next(e for e in events if e["type"] == "reply.start")
    assert start_evt == {"type": "reply.start", "reply_id": "r1"}
    deltas = [e for e in events if e["type"] == "reply.text_delta"]
    assert deltas[0] == {
        "type": "reply.text_delta",
        "reply_id": "r1",
        "delta": "你好",
        "is_final": False,
    }
    assert "secret" not in deltas[0]
    assert deltas[1]["is_final"] is True

    await stream.push_json(
        {"type": "reply.done", "reply_id": "r1", "audio_duration_ms": 1500}
    )
    await _wait_until(lambda: any(e.get("type") == "reply.done" for e in ws.events()))
    assert next(e for e in ws.events() if e["type"] == "reply.done") == {
        "type": "reply.done",
        "reply_id": "r1",
        "audio_duration_ms": 1500,
    }
    # Poll DB for settlement (async session in handler).
    for _ in range(100):
        if await _usage(api_app, data["user"]["id"]) == (1, 2):
            break
        await asyncio.sleep(0.01)
    assert await _usage(api_app, data["user"]["id"]) == (1, 2)

    # Duplicate reply.done for the same reply_id must not settle twice.
    await stream.push_json(
        {"type": "reply.done", "reply_id": "r1", "audio_duration_ms": 1500}
    )
    await _wait_until(
        lambda: sum(1 for e in ws.events() if e["type"] == "reply.done") == 2
    )
    await asyncio.sleep(0.05)
    assert await _usage(api_app, data["user"]["id"]) == (1, 2)

    # Interrupt: forwarded to bridge, reply.interrupted relayed; late done not settled.
    await stream.push_json({"type": "reply.start", "reply_id": "r2"})
    await _wait_until(
        lambda: any(
            e.get("type") == "reply.start" and e.get("reply_id") == "r2"
            for e in ws.events()
        )
    )
    await ws.push_text({"type": "session.interrupt", "reason": "user_barge_in"})
    await _wait_until(
        lambda: any(
            t.get("type") == "session.interrupt" for t in stream.sent_texts
        )
    )
    interrupt_sent = next(
        t for t in stream.sent_texts if t.get("type") == "session.interrupt"
    )
    assert interrupt_sent["reason"] == "user_barge_in"
    await _wait_until(
        lambda: any(
            e.get("type") == "reply.interrupted" and e.get("reply_id") == "r2"
            for e in ws.events()
        )
    )
    # Even if bridge sends a late done for the interrupted reply, quota is not charged.
    await stream.push_json(
        {"type": "reply.done", "reply_id": "r2", "audio_duration_ms": 9000}
    )
    await _wait_until(
        lambda: sum(1 for e in ws.events() if e["type"] == "reply.done") == 3
    )
    await asyncio.sleep(0.05)
    assert await _usage(api_app, data["user"]["id"]) == (1, 2)

    # Bridge error event: code mapped, internal message replaced by generic text.
    await stream.push_json(
        {
            "type": "error",
            "code": "NOT_FOUND",
            "message": "Traceback /opt/muse/internal path upstream body",
        }
    )
    await _wait_until(
        lambda: any(e.get("type") == "error" for e in ws.events())
    )
    err = next(e for e in ws.events() if e["type"] == "error")
    assert err["code"] == "MODEL_UNAVAILABLE"
    assert err["message"] == "model service unavailable"
    serialized = json.dumps(err).lower()
    assert "http" not in serialized and "traceback" not in serialized
    assert "opt/muse" not in serialized and "upstream" not in serialized

    # Client disconnect -> bridge stream closed, DELETE cleanup called, session closed.
    await ws.disconnect()
    await asyncio.wait_for(task, timeout=3)
    await _drain_cleanup(api_app)
    assert stream.closed is True
    assert worker_id in fake_bridge.closed
    row = await db_session.get(Session, session_id)
    await db_session.refresh(row)
    assert row.status == "closed" and row.closed_at is not None
    assert ws.close_codes[-1] == 1000


async def _usage(app, user_id: str) -> tuple[int, int]:
    async with app.state.resources.session_factory() as db:
        row = await db.scalar(
            select(QuotaUsageDaily).where(QuotaUsageDaily.user_id == user_id)
        )
        if row is None:
            return (0, 0)
        return (int(row.turns_used), int(row.video_seconds_used))




async def _ready_stream(
    api_client: httpx.AsyncClient,
    api_app,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
    email: str,
):
    headers, data, profile, session_data, token = await _start_session(
        api_client, stub_asr, email
    )
    ws, task = await _open_ws(api_app, token, session_data["id"])
    await ws.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_until(
        lambda: any(e.get("type") == "session.ready" for e in ws.events())
    )
    return ws, task, fake_bridge.streams[-1], session_data, data


async def test_realtime_ws_auth_and_session_ownership_close_codes(
    api_client: httpx.AsyncClient,
    api_app,
    db_session,
    stub_asr: StubConsentAsr,
) -> None:
    headers_a, _, profile_a, session_data, token_a = await _start_session(
        api_client, stub_asr, "m3-auth-a@example.com"
    )
    _, data_b = await register_user(api_client, email="m3-auth-b@example.com")
    login_b = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "m3-auth-b@example.com", "password": "Passw0rd123"},
    )
    token_b = login_b.json()["data"]["access_token"]
    sid = session_data["id"]

    # missing token -> 4401
    ws = FakeWebSocket(api_app, {})
    task = asyncio.create_task(realtime_session_ws(ws, sid))
    await asyncio.wait_for(task, timeout=2)
    assert ws.accepted and ws.close_codes == [4401]

    # invalid token -> 4401
    ws = FakeWebSocket(api_app, {"token": "not-a-jwt"})
    task = asyncio.create_task(realtime_session_ws(ws, sid))
    await asyncio.wait_for(task, timeout=2)
    assert ws.close_codes == [4401]

    # non-owner -> 4403 (no existence leak)
    ws = FakeWebSocket(api_app, {"token": token_b})
    task = asyncio.create_task(realtime_session_ws(ws, sid))
    await asyncio.wait_for(task, timeout=2)
    assert ws.close_codes == [4403]

    # nonexistent session -> 4403
    ws = FakeWebSocket(api_app, {"token": token_a})
    task = asyncio.create_task(realtime_session_ws(ws, "00000000-0000-4000-8000-000000000000"))
    await asyncio.wait_for(task, timeout=2)
    assert ws.close_codes == [4403]

    # wrong delivery_type (turn_mp4) -> error MODEL_UNSUPPORTED_MODE + close 4400
    turn_session = await api_client.post(
        "/api/v1/sessions",
        headers=headers_a,
        json={
            "persona_profile_id": profile_a["id"],
            "interaction_mode": "voice_direct",
            "delivery_type": "turn_mp4",
            "locale": "zh-CN",
        },
    )
    assert turn_session.status_code == 201
    ws = FakeWebSocket(api_app, {"token": token_a})
    task = asyncio.create_task(realtime_session_ws(ws, turn_session.json()["data"]["id"]))
    await asyncio.wait_for(task, timeout=2)
    assert ws.close_codes == [4400]
    assert ws.events()[-1]["type"] == "error"
    assert ws.events()[-1]["code"] == "MODEL_UNSUPPORTED_MODE"
    assert data_b["user"]["email"] == "m3-auth-b@example.com"


async def test_realtime_ws_first_message_protocol_errors(
    api_client: httpx.AsyncClient,
    api_app,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    def _settings() -> Settings:
        return api_app.state.settings

    headers, data, profile, session_data, token = await _start_session(
        api_client, stub_asr, "m3-proto@example.com"
    )
    sid = session_data["id"]

    async def _run(push=None, *, timeout_setting=None):
        previous = _settings().realtime_start_timeout_seconds
        if timeout_setting is not None:
            _settings().realtime_start_timeout_seconds = timeout_setting
        try:
            ws = FakeWebSocket(api_app, {"token": token})
            task = asyncio.create_task(realtime_session_ws(ws, sid))
            if push is not None:
                await push(ws)
            await asyncio.wait_for(task, timeout=2)
            return ws
        finally:
            _settings().realtime_start_timeout_seconds = previous

    # No first message within timeout -> close 4400
    ws = await _run(timeout_setting=0.05)
    assert ws.close_codes == [4400]

    # Invalid JSON
    ws = await _run(lambda w: w.push_raw_text("{bad"))
    assert ws.close_codes == [4400] and ws.events()[-1]["code"] == "VALIDATION_ERROR"

    # First message not session.start
    ws = await _run(lambda w: w.push_text({"type": "session.ping", "client_time_ms": 1}))
    assert ws.close_codes == [4400] and ws.events()[-1]["code"] == "VALIDATION_ERROR"

    # Wrong sample_rate
    ws = await _run(lambda w: w.push_text({"type": "session.start", "sample_rate": 8000}))
    assert ws.close_codes == [4400] and ws.events()[-1]["code"] == "VALIDATION_ERROR"

    # persona_profile_id mismatch
    async def _mismatch(w):
        await w.push_text(
            {
                "type": "session.start",
                "sample_rate": 16000,
                "persona_profile_id": "00000000-0000-4000-8000-000000000000",
            }
        )

    ws = await _run(_mismatch)
    assert ws.close_codes == [4400] and ws.events()[-1]["code"] == "VALIDATION_ERROR"

    # Binary first message instead of JSON
    ws = await _run(lambda w: w.push_bytes(_pcm()))
    assert ws.close_codes == [4400] and ws.events()[-1]["code"] == "VALIDATION_ERROR"

    # No bridge stream should have been opened by these rejected handshakes.
    assert fake_bridge.streams == []
    assert headers and data and profile


async def test_realtime_ws_bridge_failures_ready_timeout_and_cleanup(
    api_client: httpx.AsyncClient,
    api_app,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    settings: Settings = api_app.state.settings

    # --- bridge stream open failure -> error MODEL_UNAVAILABLE + close 1011 + cleanup
    headers, data, profile, session_data, token = await _start_session(
        api_client, stub_asr, "m3-bridge-open@example.com"
    )
    sid = session_data["id"]
    worker_id = session_data["worker_session_id"]
    fake_bridge.fail_stream = True
    ws, task = await _open_ws(api_app, token, sid)
    await ws.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_closed(ws)
    await asyncio.wait_for(task, timeout=2)
    await _drain_cleanup(api_app)
    assert ws.events()[-1]["type"] == "error"
    assert ws.events()[-1]["code"] == "MODEL_UNAVAILABLE"
    assert "http" not in json.dumps(ws.events()[-1]).lower()
    assert worker_id in fake_bridge.closed

    async def _new_realtime_session() -> dict:
        resp = await api_client.post(
            "/api/v1/sessions",
            headers=headers,
            json={
                "persona_profile_id": profile["id"],
                "interaction_mode": "voice_direct",
                "delivery_type": "realtime_stream",
                "locale": "zh-CN",
            },
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["data"]

    # --- ready timeout -> error MODEL_UNAVAILABLE + close 1011
    fake_bridge.fail_stream = False
    fake_bridge.stream_auto_ready = False
    sdata_timeout = await _new_realtime_session()
    previous_ready = settings.realtime_ready_timeout_seconds
    settings.realtime_ready_timeout_seconds = 0.1
    try:
        ws, task = await _open_ws(api_app, token, sdata_timeout["id"])
        await ws.push_text({"type": "session.start", "sample_rate": 16000})
        await _wait_closed(ws)
        await asyncio.wait_for(task, timeout=2)
        await _drain_cleanup(api_app)
        assert ws.events()[-1]["code"] == "MODEL_UNAVAILABLE"
        assert ws.close_codes[-1] == 1011
        assert fake_bridge.streams[-1].closed is True
    finally:
        settings.realtime_ready_timeout_seconds = previous_ready
        fake_bridge.stream_auto_ready = True

    # --- handshake QUEUE_BUSY error -> generic public message + close 1011
    fake_bridge.stream_auto_ready = False
    sdata_busy = await _new_realtime_session()
    streams_before_busy = len(fake_bridge.streams)
    ws, task = await _open_ws(api_app, token, sdata_busy["id"])
    await ws.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_until(lambda: len(fake_bridge.streams) == streams_before_busy + 1)
    stream_busy = fake_bridge.streams[-1]
    await _wait_until(lambda: len(stream_busy.sent_texts) >= 1)
    await stream_busy.push_json(
        {"type": "error", "code": "QUEUE_BUSY", "message": "/opt/internal/path busy detail"}
    )
    await _wait_closed(ws)
    await asyncio.wait_for(task, timeout=2)
    busy_err = ws.events()[-1]
    assert busy_err["code"] == "QUEUE_BUSY"
    assert busy_err["message"] == "model service is busy, please try again later"
    assert "/opt/internal" not in json.dumps(busy_err)
    assert ws.close_codes[-1] == 1011
    fake_bridge.stream_auto_ready = True

    # --- bridge closes unexpectedly after ready -> error MODEL_UNAVAILABLE + close 1011
    ws, task, stream, sdata, _ = await _ready_stream(
        api_client, api_app, stub_asr, fake_bridge, "m3-bridge-drop@example.com"
    )
    await stream.push_closed()
    await _wait_closed(ws)
    await asyncio.wait_for(task, timeout=2)
    assert ws.events()[-1]["type"] == "error"
    assert ws.events()[-1]["code"] == "MODEL_UNAVAILABLE"
    assert ws.close_codes[-1] == 1011
    assert sdata["worker_session_id"] in fake_bridge.closed
    assert headers and data and profile


async def test_realtime_ws_invalid_binary_and_oversized_frames(
    api_client: httpx.AsyncClient,
    api_app,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    async def _case(email: str, action):
        ws, task, stream, sdata, _ = await _ready_stream(
            api_client, api_app, stub_asr, fake_bridge, email
        )
        await action(ws)
        await _wait_closed(ws)
        await asyncio.wait_for(task, timeout=2)
        return ws, stream

    # shorter than 12-byte header -> error VALIDATION_ERROR + 4400
    ws, _ = await _case("m3-bin-short@example.com", lambda w: w.push_bytes(b"\x01\x00\x00"))
    assert ws.events()[-1]["code"] == "VALIDATION_ERROR" and ws.close_codes[-1] == 4400

    # reserved bytes must be zero
    bad_reserved = b"\x01\x01\x00\x00" + struct.pack(">Q", 20) + b"\x00" * 640
    ws, _ = await _case("m3-bin-reserved@example.com", lambda w: w.push_bytes(bad_reserved))
    assert ws.events()[-1]["code"] == "VALIDATION_ERROR" and ws.close_codes[-1] == 4400

    # uplink frame_type must be 0x01
    bad_type = _frame(0x02, 20, b"\x00" * 640)
    ws, _ = await _case("m3-bin-type@example.com", lambda w: w.push_bytes(bad_type))
    assert ws.events()[-1]["code"] == "VALIDATION_ERROR" and ws.close_codes[-1] == 4400

    # odd payload length -> protocol error 4400
    odd_payload = _frame(0x01, 20, b"\x00" * 639)
    ws, _ = await _case("m3-bin-odd@example.com", lambda w: w.push_bytes(odd_payload))
    assert ws.events()[-1]["code"] == "VALIDATION_ERROR" and ws.close_codes[-1] == 4400

    # timestamp > 24h -> protocol error 4400
    bad_ts = _frame(0x01, 24 * 3600 * 1000 + 1, b"\x00" * 640)
    ws, _ = await _case("m3-bin-ts@example.com", lambda w: w.push_bytes(bad_ts))
    assert ws.events()[-1]["code"] == "VALIDATION_ERROR" and ws.close_codes[-1] == 4400

    # Arbitrary even payload <=64KiB (e.g. 642B) is accepted and forwarded unchanged;
    # bridge splits it into 640B VAD chunks internally.
    ws, task, stream, sdata, _ = await _ready_stream(
        api_client, api_app, stub_asr, fake_bridge, "m3-bin-642@example.com"
    )
    frame_642 = _frame(0x01, 20, b"\x00" * 642)
    await ws.push_bytes(frame_642)
    await _wait_until(lambda: len(stream.sent_bytes) == 1)
    assert stream.sent_bytes[0] == frame_642
    assert not ws.closed
    await ws.disconnect()
    await asyncio.wait_for(task, timeout=2)

    # payload > 64KiB -> close 1009, not forwarded
    big_frame = _frame(0x01, 20, b"\x00" * (64 * 1024 + 2))
    ws, stream = await _case("m3-bin-big@example.com", lambda w: w.push_bytes(big_frame))
    assert ws.close_codes[-1] == 1009
    assert stream.sent_bytes == []

    # text frame > 16KiB -> close 1009
    ws, _ = await _case(
        "m3-text-big@example.com", lambda w: w.push_raw_text("x" * (16 * 1024 + 1))
    )
    assert ws.close_codes[-1] == 1009


async def test_realtime_ws_legacy_session_lazily_creates_worker_session(
    api_client: httpx.AsyncClient,
    api_app,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile, session_data, token = await _start_session(
        api_client, stub_asr, "m3-legacy@example.com"
    )
    sid = session_data["id"]
    row = await db_session.get(Session, sid)
    row.worker_session_id = None
    await db_session.commit()
    created_before = len(fake_bridge.created_sessions)

    ws, task = await _open_ws(api_app, token, sid)
    await ws.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_until(
        lambda: any(e.get("type") == "session.ready" for e in ws.events())
    )
    assert len(fake_bridge.created_sessions) == created_before + 1
    new_worker_id = fake_bridge.created_sessions[-1]["session_id"]
    assert fake_bridge.created_sessions[-1]["persona_profile_id"] == profile["id"]
    assert fake_bridge.streams[-1].worker_session_id
    await db_session.refresh(row)
    assert row.worker_session_id == fake_bridge.streams[-1].worker_session_id
    await ws.disconnect()
    await asyncio.wait_for(task, timeout=2)
    assert headers and data and new_worker_id


async def test_realtime_ws_guards_duplicate_reply_start_and_drops_uplink_during_reply(
    api_client: httpx.AsyncClient,
    api_app,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    ws, task, stream, session_data, _data = await _ready_stream(
        api_client, api_app, stub_asr, fake_bridge, "m3-guard@example.com"
    )
    await stream.push_json({"type": "reply.start", "reply_id": "r-active"})
    await _wait_until(lambda: any(e.get("type") == "reply.start" for e in ws.events()))

    # Uplink 0x01 while a reply is active is dropped before reaching the bridge.
    sent_before = len(stream.sent_bytes)
    await ws.push_bytes(struct.pack(">B3xQ", 0x01, 0) + b"\x01\x00" * 320)
    await ws.push_bytes(struct.pack(">B3xQ", 0x01, 20) + b"\x00" * 640)
    await asyncio.sleep(0.05)
    assert len(stream.sent_bytes) == sent_before

    # A second reply.start while the first is active is ignored (no duplicate to client).
    await stream.push_json({"type": "reply.start", "reply_id": "r-dup"})
    await stream.push_json({"type": "reply.done", "reply_id": "r-active", "audio_duration_ms": 40})
    await _wait_until(lambda: any(e.get("type") == "reply.done" for e in ws.events()))
    starts = [e for e in ws.events() if e.get("type") == "reply.start"]
    assert [e["reply_id"] for e in starts] == ["r-active"]

    # After done, uplink is forwarded again; a reused completed reply_id is ignored.
    await ws.push_bytes(struct.pack(">B3xQ", 0x01, 40) + b"\x00" * 640)
    await _wait_until(lambda: len(stream.sent_bytes) == sent_before + 1)
    await stream.push_json({"type": "reply.start", "reply_id": "r-active"})
    await stream.push_json({"type": "reply.start", "reply_id": "r-next"})
    await _wait_until(
        lambda: sum(1 for e in ws.events() if e.get("type") == "reply.start") == 2
    )
    assert [e["reply_id"] for e in ws.events() if e.get("type") == "reply.start"] == [
        "r-active",
        "r-next",
    ]

    await ws.disconnect()
    await asyncio.wait_for(task, timeout=2)
    await _drain_cleanup(api_app)
    assert session_data


async def test_realtime_ws_rejects_duplicate_active_stream_and_closed_session(
    api_client: httpx.AsyncClient,
    api_app,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile, sdata, token = await _start_session(
        api_client, stub_asr, "m3-active@example.com"
    )
    sid = sdata["id"]
    ws1, task1 = await _open_ws(api_app, token, sid)
    await ws1.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_until(
        lambda: any(e.get("type") == "session.ready" for e in ws1.events())
    )

    # Second concurrent WS for the same session is rejected (close 4400).
    ws2, task2 = await _open_ws(api_app, token, sid)
    await ws2.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_closed(ws2)
    await asyncio.wait_for(task2, timeout=2)
    assert ws2.events()[-1] == {
        "type": "error",
        "code": "VALIDATION_ERROR",
        "message": "session already has an active stream",
    }
    assert ws2.close_codes[-1] == 4400
    assert not ws1.closed

    # Close first stream -> session marked closed; reconnect rejected.
    await ws1.disconnect()
    await asyncio.wait_for(task1, timeout=2)
    await _drain_cleanup(api_app)
    row = await db_session.get(Session, sid)
    await db_session.refresh(row)
    assert row.status == "closed"

    ws3, task3 = await _open_ws(api_app, token, sid)
    await ws3.push_text({"type": "session.start", "sample_rate": 16000})
    await _wait_closed(ws3)
    await asyncio.wait_for(task3, timeout=2)
    assert ws3.events()[-1] == {
        "type": "error",
        "code": "VALIDATION_ERROR",
        "message": "session is closed",
    }
    assert ws3.close_codes[-1] == 4400
    assert headers and data and profile and fake_bridge
