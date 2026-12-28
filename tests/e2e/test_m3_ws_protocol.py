"""M3 跨模块实时 WS 端到端测试（真实 backend:8000 + session_bridge:18092 + ASR:18091）。

覆盖：
- 公开 WS 鉴权/close code：无 token/bad token 4401；他人 session/不存在 4403；
- 首条非 session.start / 非法帧 → error VALIDATION_ERROR + close 4400；>64KiB → 1009；
- session.start → session.ready{id}; session.ping → session.pong 回显；
- 真实一轮：SAPI 中文语音 0x01 20ms/640B + 900ms 静音触发 VAD →
  reply.start / reply.text_delta（只读旁路）/ 0x02 PCM / 0x03 JPEG / reply.done；
  12B 大端帧头、时间戳严格递增、20ms 音频帧、512x512 JPEG、帧数≈25fps×时长、
  audio_duration_ms 与音频帧对齐、配额结算 1 轮 + ceil(ms/1000) 秒；
- 打断：session.interrupt → reply.interrupted ≤1s、此后无旧 reply 帧/无 reply.done、不扣配额；
- 关闭：WS 关闭后 session.status=closed、上游 DELETE 清理（DB 检查）。

运行（需隧道 13306/16380/16381 与本地 8000/18091/18092 就绪）：
  backend/.venv/Scripts/python.exe -m pytest tests/e2e/test_m3_ws_protocol.py -q -o addopts=""
"""
from __future__ import annotations

import array
import io
import json
import math
import struct
import tempfile
import time
import wave
from pathlib import Path

import httpx
import pytest
import websockets
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from conftest import (
    BASE_URL,
    E2eUser,
    db_cursor,
    make_verified_profile,
    require_session_created_or_skip,
    synthesize_chinese_wav,
)

WS_BASE = BASE_URL.replace("https://", "wss://").replace("http://", "ws://") + "/ws/v1"


def _close_code(exc: ConnectionClosed):
    rcvd = getattr(exc, "rcvd", None)
    return getattr(rcvd, "code", None) if rcvd is not None else getattr(exc, "code", None)


def _wait_closed_code(ws, timeout: float = 5.0) -> int:
    try:
        while True:
            msg = ws.recv(timeout=timeout)
            if isinstance(msg, str):
                continue
    except ConnectionClosed as exc:
        code = _close_code(exc)
        assert code is not None, "expected close code"
        return int(code)


def _recv_json(ws, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError("timeout waiting for JSON message")
        msg = ws.recv(timeout=remaining)
        if isinstance(msg, str):
            return json.loads(msg)


def _connect(ws_url: str):
    return connect(ws_url, open_timeout=10, max_size=4 * 1024 * 1024)


def _new_session(http: httpx.Client, user: E2eUser, persona_id: str) -> dict:
    resp = http.post(
        "/sessions",
        headers=user.headers,
        json={
            "persona_profile_id": persona_id,
            "interaction_mode": "voice_direct",
            "delivery_type": "realtime_stream",
            "locale": "zh-CN",
        },
    )
    return require_session_created_or_skip(resp)


def _ws_url(session_id: str, token: str) -> str:
    return f"{WS_BASE}/sessions/{session_id}?token={token}"


def _frame(ftype: int, ts: int, payload: bytes) -> bytes:
    return struct.pack(">B3xQ", ftype, ts) + payload


def _parse_frame(data: bytes):
    assert isinstance(data, (bytes, bytearray)) and len(data) >= 12, "binary frame must have 12B header"
    ftype, ts = struct.unpack(">B3xQ", data[:12])
    assert data[1:4] == b"\x00\x00\x00", "reserved header bytes must be zero"
    return ftype, ts, data[12:]


def _jpeg_size(data: bytes) -> tuple[int, int]:
    assert data[:2] == b"\xff\xd8", "JPEG must start with SOI"
    assert data[-2:] == b"\xff\xd9", "JPEG must end with EOI"
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        while i < len(data) and data[i] == 0xFF:
            i += 1
        if i >= len(data):
            break
        marker = data[i]
        i += 1
        if marker in (0xD8, 0xD9):
            continue
        if marker == 0xDA:  # SOS -> scan data follows
            break
        assert i + 2 <= len(data), "truncated JPEG segment"
        seg_len = struct.unpack(">H", data[i : i + 2])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3):
            assert i + 7 <= len(data)
            height, width = struct.unpack(">HH", data[i + 3 : i + 7])
            return width, height
        i += seg_len
    raise AssertionError("JPEG SOF segment not found")


def _speech_frames(text: str, *, silence_ms: int = 900) -> list[bytes]:
    """Synthesize speech with Windows SAPI -> 16 kHz mono s16le 640B/20ms frames + trailing silence."""
    with tempfile.TemporaryDirectory(prefix="muse_m3_") as tmp:
        wav_path = Path(tmp) / "speech.wav"
        if not synthesize_chinese_wav(text, wav_path):
            pytest.skip("no Windows Chinese SAPI voice available")
        with wave.open(str(wav_path), "rb") as w:
            assert w.getsampwidth() == 2, "expected 16-bit SAPI WAV"
            channels = w.getnchannels()
            rate = w.getframerate()
            raw = w.readframes(w.getnframes())
    samples = array.array("h")
    samples.frombytes(raw)
    if channels > 1:
        mono = array.array("h", [0]) * (len(samples) // channels)
        for i in range(len(mono)):
            mono[i] = int(sum(samples[i * channels + c] for c in range(channels)) / channels)
        samples = mono
    # Linear resample to 16 kHz.
    out = array.array("h")
    if rate == 16000:
        out = samples
    else:
        ratio = rate / 16000.0
        n_out = max(1, int(len(samples) / ratio))
        for i in range(n_out):
            pos = i * ratio
            i0 = int(pos)
            frac = pos - i0
            a = samples[i0] if i0 < len(samples) else 0
            b = samples[i0 + 1] if i0 + 1 < len(samples) else a
            out.append(int(a + (b - a) * frac))
    pcm = out.tobytes()
    frames: list[bytes] = []
    for off in range(0, len(pcm), 640):
        chunk = pcm[off : off + 640]
        if len(chunk) < 640:
            chunk += b"\x00" * (640 - len(chunk))
        frames.append(chunk)
    frames.extend([b"\x00" * 640] * (silence_ms // 20))
    return frames


def _send_audio(ws, frames: list[bytes], start_ts: int = 0) -> int:
    ts = start_ts
    for pcm in frames:
        ws.send(_frame(0x01, ts, pcm))
        ts += 20
    return ts


@pytest.fixture(scope="module")
def m3_profile(http: httpx.Client, user_a: E2eUser) -> dict:
    return make_verified_profile(http, user_a, name="M3 实时联调底档")


def _quota_row(user_id: str):
    with db_cursor() as cur:
        cur.execute(
            "SELECT turns_used, video_seconds_used, usage_date FROM quota_usage_daily "
            "WHERE user_id=%s ORDER BY usage_date DESC LIMIT 1",
            (user_id,),
        )
        return cur.fetchone()


def _session_status(session_id: str) -> str | None:
    with db_cursor() as cur:
        cur.execute("SELECT status FROM sessions WHERE id=%s", (session_id,))
        row = cur.fetchone()
        return row["status"] if row else None


def test_m3_ws_auth_and_protocol_errors(
    http: httpx.Client, user_a: E2eUser, user_b: E2eUser, m3_profile: dict
) -> None:
    # --- auth: missing / bad token -> 4401; other owner / nonexistent -> 4403 ---
    for url in (
        f"{WS_BASE}/sessions/00000000-0000-0000-0000-000000000000",
        f"{WS_BASE}/sessions/00000000-0000-0000-0000-000000000000?token=bad.token.value",
    ):
        with _connect(url) as ws:
            assert _wait_closed_code(ws) == 4401

    with _connect(f"{WS_BASE}/sessions/00000000-0000-0000-0000-000000000000?token={user_a.token}") as ws:
        assert _wait_closed_code(ws) == 4403

    # create real session (not consumed until WS start+stream)
    persona_id = m3_profile["profile"]["id"]
    session = _new_session(http, user_a, persona_id)
    with _connect(_ws_url(session["id"], user_b.token)) as ws:
        assert _wait_closed_code(ws) == 4403  # non-owner -> 4403, no existence leak

    # --- first message not session.start -> error VALIDATION_ERROR + close 4400 ---
    with _connect(_ws_url(session["id"], user_a.token)) as ws:
        ws.send(json.dumps({"type": "session.ping", "client_time_ms": 1}))
        err = _recv_json(ws)
        assert err["type"] == "error" and err["code"] == "VALIDATION_ERROR"
        assert _wait_closed_code(ws) == 4400

    # --- invalid binary frame (>64KiB) / reserved bytes -> 4400, >64KiB -> 1009 ---
    for bad_frame, expected_close in (
        (b"\x00" * 10, 4400),  # <12 header
        (_frame(0x01, 0, b"\x00" * 640)[:3] + b"\x01\x00\x00" + b"\x00" * 640, 4400),  # reserved byte != 0
        (_frame(0x02, 0, b"\x00" * 640), 4400),  # non-0x01 uplink
        (_frame(0x01, 0, b"\x00" * 641), 4400),  # odd payload
        (_frame(0x01, 24 * 60 * 60 * 1000 + 20, b"\x00" * 640), 4400),  # ts > 24h
        (_frame(0x01, 0, b"\x00" * (64 * 1024 + 2)), 1009),  # >64KiB
    ):
        s = _new_session(http, user_a, persona_id)
        with _connect(_ws_url(s["id"], user_a.token)) as ws:
            ws.send(
                json.dumps(
                    {
                        "type": "session.start",
                        "sample_rate": 16000,
                        "persona_profile_id": persona_id,
                    }
                )
            )
            ready = _recv_json(ws, 15)
            assert ready["type"] == "session.ready" and ready["session_id"] == s["id"]
            ws.send(bad_frame)
            if expected_close == 4400:
                err = _recv_json(ws)
                assert err["type"] == "error" and err["code"] == "VALIDATION_ERROR", err
            assert _wait_closed_code(ws, 8) == expected_close


def _consume_turn(ws, *, timeout_s: float = 90.0) -> dict:
    frames: list[tuple[int, int, int]] = []
    events = []
    texts: list[str] = []
    reply_id = None
    deadline = time.monotonic() + timeout_s
    while True:
        remaining = deadline - time.monotonic()
        assert remaining > 0, "timeout waiting for reply.done"
        msg = ws.recv(timeout=remaining)
        if isinstance(msg, (bytes, bytearray)):
            ftype, ts, payload = _parse_frame(bytes(msg))
            assert ftype in (0x02, 0x03), f"unexpected server frame type {ftype:#x}"
            frames.append((ftype, ts, len(payload)))
            continue
        data = json.loads(msg)
        mtype = data.get("type")
        if mtype == "reply.start":
            reply_id = data["reply_id"]
            events.append(data)
        elif mtype == "reply.text_delta":
            assert set(data) <= {"type", "reply_id", "delta", "is_final"}, f"internal fields leaked: {data.keys()}"
            if reply_id is None:
                reply_id = data["reply_id"]
            assert data["reply_id"] == reply_id
            texts.append(data["delta"])
        elif mtype == "reply.interrupted":
            events.append(data)
        elif mtype == "reply.done":
            assert data.get("reply_id") == reply_id
            events.append(data)
            break
        elif mtype == "error":
            raise AssertionError(f"WS error during turn: {data}")
        else:
            events.append(data)
    return {"reply_id": reply_id, "frames": frames, "events": events, "text": "".join(texts)}


def test_m3_ws_full_turn_cleanup_and_quota(http: httpx.Client, user_a: E2eUser, m3_profile: dict) -> None:
    persona_id = m3_profile["profile"]["id"]
    session = _new_session(http, user_a, persona_id)
    assert session["ws_path"] == f"/ws/v1/sessions/{session['id']}"
    before = _quota_row(user_a.id)

    with _connect(_ws_url(session["id"], user_a.token)) as ws:
        ws.send(json.dumps({"type": "session.start", "sample_rate": 16000, "persona_profile_id": persona_id}))
        ready = _recv_json(ws, 15)
        assert ready["type"] == "session.ready"
        assert ready["session_id"] == session["id"]
        assert "worker_session_id" not in ready

        # ping/pong local echo
        ws.send(json.dumps({"type": "session.ping", "client_time_ms": 123456}))
        pong = _recv_json(ws, 5)
        assert pong["type"] == "session.pong" and pong["client_time_ms"] == 123456

        # speech + 900ms silence triggers VAD on bridge
        speech = _speech_frames("你好，请用一句话介绍你自己。", silence_ms=900)
        t0 = time.monotonic()
        _send_audio(ws, speech)
        result = _consume_turn(ws, timeout_s=100.0)
        elapsed = time.monotonic() - t0

        # --- event assertions ---
        starts = [e for e in result["events"] if e["type"] == "reply.start"]
        dones = [e for e in result["events"] if e["type"] == "reply.done"]
        assert len(starts) == 1 and len(dones) == 1
        assert result["reply_id"]
        assert result["text"], "expected reply.text_delta text"
        assert all("reply_id" in e for e in result["events"] if e["type"].startswith("reply."))

        # --- frame assertions ---
        audio = [(ts, ln) for ft, ts, ln in result["frames"] if ft == 0x02]
        video = [(ts, ln) for ft, ts, ln in result["frames"] if ft == 0x03]
        assert len(audio) >= 20, f"expected audio frames, got {len(audio)}"
        assert len(video) >= 10, f"expected video frames, got {len(video)}"
        assert all(ln == 640 for _, ln in audio), "0x02 payload must be 640B (20ms @16k)"
        # timestamps strictly increasing across interleaved frames
        timestamps = [ts for _, ts, _ in result["frames"]]
        assert all(b > a for a, b in zip(timestamps, timestamps[1:])), "timestamps must be strictly increasing"
        assert timestamps[0] >= 0
        # 2x20ms audio per 40ms tick + 1 video (+30ms) => audio count = 2x video ticks (tolerance 1 tick)
        assert abs(len(audio) - 2 * len(video)) <= 2, (len(audio), len(video))
        # video JPEG 512x512 SOI/EOI valid (decode first & last via frame stored? re-check lengths/headers not available here)
        done_ms = int(dones[0]["audio_duration_ms"])
        expected_audio_ms = len(audio) * 20
        assert abs(done_ms - expected_audio_ms) <= 40, (done_ms, expected_audio_ms)
        # 25 fps video over duration
        expected_video = round(done_ms / 1000 * 25)
        assert abs(len(video) - expected_video) <= 2, (len(video), expected_video)
        assert set(dones[0]) == {"type", "reply_id", "audio_duration_ms"}

        # close WS -> cleanup
    # Wait for cleanup async (DELETE bridge + session closed)
    deadline = time.monotonic() + 8
    status = _session_status(session["id"])
    while status != "closed" and time.monotonic() < deadline:
        time.sleep(0.3)
        status = _session_status(session["id"])
    assert status == "closed", f"session should be closed after WS disconnect, got {status}"

    # quota settlement: 1 turn + ceil(audio_duration_ms/1000) seconds (row may be created now)
    expected_seconds = math.ceil(done_ms / 1000)
    deadline = time.monotonic() + 5
    after = _quota_row(user_a.id)
    while after is None and time.monotonic() < deadline:
        time.sleep(0.3)
        after = _quota_row(user_a.id)
    assert after is not None, "quota row not created after reply.done"
    prev_turns = int(before["turns_used"]) if before else 0
    prev_seconds = int(before["video_seconds_used"]) if before else 0
    assert int(after["turns_used"]) == prev_turns + 1, (before, after)
    assert int(after["video_seconds_used"]) == prev_seconds + expected_seconds, (before, after, expected_seconds)
    print(f"[M3 e2e] turn done audio_frames={len(audio)} video_frames={len(video)} "
          f"audio_duration_ms={done_ms} elapsed_s={elapsed:.1f} text_len={len(result['text'])}")


def test_m3_ws_jpeg_sizes_and_interrupt_no_stale_frames(http: httpx.Client, user_a: E2eUser, m3_profile: dict) -> None:
    persona_id = m3_profile["profile"]["id"]
    session = _new_session(http, user_a, persona_id)
    before = _quota_row(user_a.id)
    jpeg_sizes: set[tuple[int, int]] = set()
    interrupted_id = None
    interrupt_sent_at = None
    interrupted_at = None
    after_interrupt_frames = 0
    done_after_interrupt = False

    with _connect(_ws_url(session["id"], user_a.token)) as ws:
        ws.send(json.dumps({"type": "session.start", "sample_rate": 16000, "persona_profile_id": persona_id}))
        ready = _recv_json(ws, 15)
        assert ready["type"] == "session.ready" and ready["session_id"] == session["id"]

        speech = _speech_frames("你好，请简短回应。", silence_ms=900)
        _send_audio(ws, speech)

        deadline = time.monotonic() + 100
        seen_frames_after_start = 0
        while True:
            remaining = deadline - time.monotonic()
            assert remaining > 0, "timeout waiting for reply.start/frames before interrupt"
            msg = ws.recv(timeout=remaining)
            if isinstance(msg, (bytes, bytearray)):
                ftype, ts, payload = _parse_frame(bytes(msg))
                assert ftype in (0x02, 0x03)
                if ftype == 0x03:
                    w, h = _jpeg_size(payload)
                    jpeg_sizes.add((w, h))
                    assert (w, h) == (512, 512), f"unexpected video size {(w, h)}"
                seen_frames_after_start += 1
                if interrupted_id and seen_frames_after_start >= 3:
                    break
                continue
            data = json.loads(msg)
            if data.get("type") == "reply.start":
                assert data.get("reply_id")
                # Wait until at least 3 frames (or interrupt soon after first frame once received)
            elif data.get("type") == "reply.text_delta":
                continue
            elif data.get("type") == "reply.done":
                raise AssertionError("reply.done arrived before interrupt could be sent")
            elif data.get("type") == "error":
                raise AssertionError(f"WS error before interrupt: {data}")
            # We cannot know the reply_id if reply.start came; track it.
            if data.get("type") == "reply.start":
                interrupted_id = data["reply_id"]
            if interrupted_id and seen_frames_after_start >= 3:
                break

        assert interrupted_id is not None
        assert len(jpeg_sizes) >= 1, "expected at least one 512x512 JPEG frame before interrupt"
        ws.send(json.dumps({"type": "session.interrupt", "reason": "user_barge_in"}))
        interrupt_sent_at = time.monotonic()

        # Read until reply.interrupted, checking race/no done.
        deadline = interrupt_sent_at + 3.0
        while True:
            remaining = deadline - time.monotonic()
            assert remaining > 0, "timeout waiting for reply.interrupted after interrupt"
            msg = ws.recv(timeout=remaining)
            if isinstance(msg, (bytes, bytearray)):
                _parse_frame(bytes(msg))  # in-flight frame before terminal event is allowed
                continue
            data = json.loads(msg)
            if data.get("type") == "reply.interrupted":
                assert data.get("reply_id") == interrupted_id
                interrupted_at = time.monotonic()
                break
            if data.get("type") == "reply.done":
                raise AssertionError(f"reply.done arrived instead of reply.interrupted: {data}")
            if data.get("type") == "error":
                raise AssertionError(f"WS error on interrupt: {data}")

        assert interrupted_at - interrupt_sent_at <= 1.0, f"interrupt latency {interrupted_at - interrupt_sent_at:.3f}s > 1s"

        # After reply.interrupted: no frames/done for the interrupted reply (drain 1.2s).
        drain_until = time.monotonic() + 1.2
        while True:
            remaining = drain_until - time.monotonic()
            if remaining <= 0:
                break
            try:
                msg = ws.recv(timeout=remaining)
            except TimeoutError:
                break
            if isinstance(msg, (bytes, bytearray)):
                after_interrupt_frames += 1
            else:
                data = json.loads(msg)
                if data.get("type") == "reply.done" and data.get("reply_id") == interrupted_id:
                    done_after_interrupt = True
                if data.get("type") == "error":
                    raise AssertionError(f"WS error after interrupt: {data}")

    assert after_interrupt_frames == 0, f"received {after_interrupt_frames} frames after reply.interrupted"
    assert not done_after_interrupt, "reply.done must not arrive for interrupted reply"

    # cleanup + no quota charge for interrupted turn
    deadline = time.monotonic() + 8
    status = _session_status(session["id"])
    while status != "closed" and time.monotonic() < deadline:
        time.sleep(0.3)
        status = _session_status(session["id"])
    assert status == "closed"
    time.sleep(0.5)
    after = _quota_row(user_a.id)
    prev_turns = int(before["turns_used"]) if before else 0
    prev_seconds = int(before["video_seconds_used"]) if before else 0
    after_turns = int(after["turns_used"]) if after else 0
    after_seconds = int(after["video_seconds_used"]) if after else 0
    assert after_turns == prev_turns, (before, after)
    assert after_seconds == prev_seconds, (before, after)
    print(f"[M3 e2e] interrupt latency={(interrupted_at - interrupt_sent_at) * 1000:.1f}ms "
          f"frames_after=0 jpeg_sizes={sorted(jpeg_sizes)}")
