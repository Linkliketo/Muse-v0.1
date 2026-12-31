"""M3 live WebSocket smoke against a real backend + bridge (contract ws-protocol v0.1.0).

Flow: login -> POST /sessions(realtime_stream, model_version_id) -> connect WS with token ->
session.start -> session.ready -> push 0x01 16k PCM silence frames (640B / 20ms) to trigger a turn ->
send 0x01 16k PCM tone + silence to trigger VAD -> receive reply.start / reply.text_delta / 0x02 PCM / 0x03 JPEG -> session.interrupt -> reply.interrupted.

Credentials are read ONLY from environment variables (never printed, never stored in repo):
  M3_USER_EMAIL / M3_USER_PASSWORD
  M3_PERSONA_ID (a consent-verified persona owned by that user; e.g. created online)
Optional:
  M3_API_BASE (default https://sentiluna.linkling.cn/api/v1)
  M3_WS_BASE  (default derived: wss://<host>/ws/v1)
"""
from __future__ import annotations

import asyncio
import io
import json
import math
import os
import struct
import sys
import time
from datetime import datetime, timezone

import requests
import websockets
from PIL import Image

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def ws_url_from_session(api_base: str, ws_path: str, token: str) -> str:
    if ws_path.startswith("ws://") or ws_path.startswith("wss://"):
        base = ws_path
    else:
        ws_base = os.environ.get("M3_WS_BASE", "")
        if not ws_base:
            parsed = requests.utils.urlparse(api_base)
            scheme = "wss" if parsed.scheme == "https" else "ws"
            ws_base = f"{scheme}://{parsed.netloc}/ws/v1"
        ws_base = ws_base.rstrip("/")
        if ws_path.startswith("/ws/v1/"):
            parsed = requests.utils.urlparse(ws_base)
            origin = f"{parsed.scheme}://{parsed.netloc}"
            base = origin + ws_path
        else:
            base = ws_base + "/" + ws_path.lstrip("/")
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}token={requests.utils.quote(token, safe='')}"


def frame(frame_type: int, timestamp_ms: int, payload: bytes) -> bytes:
    return struct.pack(">B3xQ", frame_type, timestamp_ms) + payload


async def run_ws(ws_url: str, persona_id: str) -> None:
    print("[3] Connect WS, session.start -> session.ready", flush=True)
    async with websockets.connect(ws_url, open_timeout=15, max_size=3 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "session.start", "sample_rate": 16000, "persona_profile_id": persona_id}))
        ready = None
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            msg = await asyncio.wait_for(ws.recv(), timeout=5)
            if isinstance(msg, str):
                data = json.loads(msg)
                if data.get("type") == "session.ready":
                    ready = data
                    break
                if data.get("type") == "error":
                    raise AssertionError(f"WS error before ready: {data}")
        check(ready is not None and ready.get("session_id"), "session.ready received")
        print("  session.ready ok; pushing 1.0s of 0x01 16k PCM tone + 1.0s silence (640B / 20ms) to trigger VAD", flush=True)

        sent = 0
        # Synthetic speech-like 220 Hz tone (RMS well above bridge VAD threshold 350) followed by >=700ms silence.
        for i in range(100):
            ts = i * 20
            if i < 50:
                payload = b"".join(
                    struct.pack("<h", int(7000 * math.sin(2 * math.pi * 220 * (ts + n) / 1000)))
                    for n in range(320)
                )
            else:
                payload = bytes(640)
            await ws.send(frame(0x01, ts, payload))
            sent += 1
            await asyncio.sleep(0.02)
        trigger_done = time.monotonic()
        print(f"  sent {sent} client frames (0x01, 640B, timestamp 0..{(sent - 1) * 20}ms); VAD silence complete, waiting for reply", flush=True)

        reply_start_time = time.monotonic()
        reply_start_at: float | None = None
        first_audio_at: float | None = None
        first_video_at: float | None = None
        audio_timestamps: list[int] = []
        video_timestamps: list[int] = []
        reply_started = False
        audio_frames = 0
        video_frames = 0
        text_deltas: list[str] = []
        first_jpeg_size = None
        interrupted_ok = False
        interrupt_sent = False
        turn_started_at = time.monotonic()
        while True:
            remaining = 40 - (time.monotonic() - reply_start_time)
            if remaining <= 0:
                break
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=min(remaining, 4.0))
            except asyncio.TimeoutError:
                if not reply_started and time.monotonic() - reply_start_time > 30:
                    break
                continue
            if isinstance(msg, str):
                data = json.loads(msg)
                mtype = data.get("type")
                if mtype == "error":
                    raise AssertionError(f"WS error event: {data}")
                if mtype == "reply.start":
                    reply_started = True
                    reply_start_at = time.monotonic()
                    print(f"  reply.start after {time.monotonic() - reply_start_time:.2f}s", flush=True)
                elif mtype == "reply.text_delta":
                    text_deltas.append(str(data.get("delta", "")))
                elif mtype == "reply.done":
                    print(f"  reply.done (audio {data.get('audio_duration_ms')}ms)", flush=True)
                    break
                elif mtype == "reply.interrupted":
                    interrupted_ok = True
                    print("  reply.interrupted received", flush=True)
                    break
            elif isinstance(msg, (bytes, bytearray)):
                if len(msg) < 12:
                    continue
                ftype = msg[0]
                ts = struct.unpack(">Q", msg[4:12])[0]
                payload = msg[12:]
                if ftype == 0x02:
                    check(len(payload) == 640, f"server 0x02 payload should be 640 bytes, got {len(payload)}")
                    audio_frames += 1
                    audio_timestamps.append(ts)
                    if first_audio_at is None:
                        first_audio_at = time.monotonic()
                        print(f"  first 0x02 audio received {(first_audio_at - trigger_done) * 1000:.0f}ms after trigger_done (ts={ts})", flush=True)
                elif ftype == 0x03:
                    video_frames += 1
                    video_timestamps.append(ts)
                    if first_video_at is None:
                        first_video_at = time.monotonic()
                        print(f"  first 0x03 video received {(first_video_at - trigger_done) * 1000:.0f}ms after trigger_done (ts={ts})", flush=True)
                    if first_jpeg_size is None and len(payload) > 100:
                        img = Image.open(io.BytesIO(payload))
                        first_jpeg_size = img.size
                        check(img.size == (512, 512), f"JPEG should be 512x512, got {img.size}")
                        img.load()
                if not interrupt_sent and reply_started and (audio_frames >= 15 or video_frames >= 10):
                    await ws.send(json.dumps({"type": "session.interrupt", "reason": "user_barge_in"}))
                    interrupt_sent = True
                    print(f"  sent session.interrupt after {audio_frames} audio + {video_frames} video frames", flush=True)

        check(reply_started, "reply.start received from real bridge")
        if reply_start_at is not None:
            print(f"  timings: reply.start={(reply_start_at - trigger_done) * 1000:.0f}ms first_audio={(first_audio_at - trigger_done) * 1000 if first_audio_at else -1:.0f}ms first_video={(first_video_at - trigger_done) * 1000 if first_video_at else -1:.0f}ms", flush=True)
        check(audio_frames > 0, f"received 0x02 audio frames: {audio_frames}")
        check(video_frames > 0, f"received 0x03 JPEG frames: {video_frames}")
        check(bool(text_deltas), "received reply.text_delta frames")
        check(first_jpeg_size == (512, 512), f"first JPEG decoded 512x512: {first_jpeg_size}")
        if not interrupted_ok:
            await ws.send(json.dumps({"type": "session.interrupt", "reason": "user_barge_in"}))
            try:
                end = time.monotonic() + 8
                while time.monotonic() < end and not interrupted_ok:
                    msg = await asyncio.wait_for(ws.recv(), timeout=3)
                    if isinstance(msg, str):
                        data = json.loads(msg)
                        if data.get("type") == "reply.interrupted":
                            interrupted_ok = True
            except Exception:
                pass
        check(interrupted_ok, "reply.interrupted received after session.interrupt")
        print(f"  received audio={audio_frames} video={video_frames} text_chunks={len(text_deltas)}; interrupt ok", flush=True)


def main() -> None:
    api_base = os.environ.get("M3_API_BASE", "https://sentiluna.linkling.cn/api/v1").rstrip("/")
    email = os.environ.get("M3_USER_EMAIL", "")
    password = os.environ.get("M3_USER_PASSWORD", "")
    persona_id = os.environ.get("M3_PERSONA_ID", "")
    check(bool(email and password), "set M3_USER_EMAIL / M3_USER_PASSWORD")
    check(bool(persona_id), "set M3_PERSONA_ID to a consent-verified persona owned by the user")

    print("[1] Login + models/persona check", flush=True)
    login = requests.post(f"{api_base}/auth/login", json={"email": email, "password": password}, timeout=20)
    check(login.status_code == 200, f"login failed: {login.status_code} {login.text[:160]}")
    token = login.json()["data"]["access_token"]
    user = login.json()["data"]["user"]
    headers = {"Authorization": f"Bearer {token}"}
    personas = requests.get(f"{api_base}/persona-profiles", headers=headers, timeout=20)
    check(personas.status_code == 200, f"persona list failed: {personas.status_code}")
    persona = next((p for p in personas.json()["data"]["items"] if p["id"] == persona_id), None)
    check(persona is not None and persona.get("is_voice_consent_verified"), "M3_PERSONA_ID must be a consent-verified persona of this user")
    models = requests.get(f"{api_base}/models", timeout=20)
    check(models.status_code == 200, "models list failed")
    muse = next((m for m in models.json()["data"]["items"] if m["series_slug"] == "muse"), None)
    check(muse is not None, "muse model not found")
    print(f"  login ok ({user.get('email')}); persona verified; muse model {muse['model_key']} id={muse['id'][:8]}...", flush=True)

    print("[2] POST /sessions (delivery_type=realtime_stream, model_version_id)", flush=True)
    sess = requests.post(
        f"{api_base}/sessions",
        headers=headers,
        json={
            "persona_profile_id": persona_id,
            "model_version_id": muse["id"],
            "interaction_mode": "voice_direct",
            "delivery_type": "realtime_stream",
            "locale": "zh-CN",
        },
        timeout=35,
    )
    check(sess.status_code == 201, f"create realtime session failed: {sess.status_code} {sess.text[:240]}")
    session = sess.json()["data"]
    check(session.get("model_version_id") == muse["id"], "session echoes model_version_id")
    ws_path = session.get("ws_path")
    check(bool(ws_path), f"ws_path missing: {session}")
    ws_url = ws_url_from_session(api_base, ws_path, token)
    print("  session created; ws_path ok", flush=True)
    asyncio.run(run_ws(ws_url, persona_id))
    print("M3 LIVE WS SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
