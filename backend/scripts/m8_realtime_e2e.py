"""Real realtime WS end-to-end recheck (MUSE-M8-02).

Measures the public/browser path without any mock:
  login -> POST /sessions (bridge create) -> WS connect -> session.start/session.ready
  -> ping RTT -> Turn 1 normal (VAD -> reply.start/text/0x02/0x03/reply.done)
  -> Turn 2 barge-in (session.interrupt -> reply.interrupted, 0 frames / 0 done after)
  -> close -> cleanup.

Credentials are read from environment only (never printed):
  M8_USER_EMAIL / M8_USER_PASSWORD / M8_PERSONA_ID
Optional:
  M8_API_BASE (default https://sentiluna.linkling.cn/api/v1)
  M8_WS_BASE  (default derived from M8_API_BASE; e.g. ws://127.0.0.1:18100)
  M8_MODEL_ID (default 1232aafd-84aa-5a11-8eb6-15560a00fcbb)
  M8_SKIP_INTERRUPT=1 to run only the normal turn
Exit code 0 on PASS, 1 on failure. JSON summary is printed on the last line.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import statistics
import struct
import sys
import time
import wave
from typing import Any

import httpx
from websockets.asyncio.client import connect

HDR = struct.Struct(">B3xQ")
TURN_AUDIO_FRAMES = 50  # 1.0s speech-like 220Hz tone (RMS ~4950 > bridge VAD 350)
TURN_SILENCE_FRAMES = 45  # 900ms silence >= 700ms VAD end
MODEL_ID_DEFAULT = "1232aafd-84aa-5a11-8eb6-15560a00fcbb"


def _ws_base(api_base: str) -> str:
    ws = os.environ.get("M8_WS_BASE", "").strip()
    if ws:
        return ws.rstrip("/")
    parsed = httpx.URL(api_base)
    return f"wss://{parsed.netloc}" if parsed.scheme == "https" else f"ws://{parsed.netloc}"


def _pcm_tone_frame(index: int) -> bytes:
    return b"".join(
        struct.pack("<h", int(7000 * math.sin(2 * math.pi * 220 * (index * 20 + n) / 1000)))
        for n in range(320)
    )


def _jpeg_dims(data: bytes) -> tuple[int, int] | None:
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(data[i + 7 : i + 9], "big"), int.from_bytes(
                data[i + 5 : i + 7], "big"
            )
        if marker in (0xD8, 0xD9):
            i += 2
            continue
        if i + 4 > len(data):
            break
        i += 2 + int.from_bytes(data[i + 2 : i + 4], "big")
    return None


def _load_speech_frames(path: str) -> list[bytes]:
    with wave.open(path, "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("M8_SPEECH_WAV must be 16-bit PCM")
    samples = list(struct.unpack("<" + "h" * (len(raw) // 2), raw))
    if ch > 1:
        samples = [sum(samples[i : i + ch]) // ch for i in range(0, len(samples), ch)]
    if sr != 16000:
        out_len = max(1, int(len(samples) * 16000 / sr))
        res: list[int] = []
        for i in range(out_len):
            pos = i * (len(samples) - 1) / max(1, out_len - 1)
            lo = int(pos)
            hi = min(lo + 1, len(samples) - 1)
            frac = pos - lo
            res.append(int(samples[lo] * (1 - frac) + samples[hi] * frac))
        samples = res
    pcm = struct.pack("<" + "h" * len(samples), *samples)
    if len(pcm) % 640:
        pcm += b"\x00" * (640 - len(pcm) % 640)
    return [pcm[i : i + 640] for i in range(0, len(pcm), 640)]


async def _send_turn(ws, start_ts: int, speech_frames: list[bytes] | None = None) -> int:
    ts = start_ts
    if speech_frames:
        for payload in speech_frames:
            await ws.send(HDR.pack(0x01, ts) + payload)
            ts += 20
            await asyncio.sleep(0.02)
    else:
        for i in range(TURN_AUDIO_FRAMES):
            await ws.send(HDR.pack(0x01, ts) + _pcm_tone_frame(i))
            ts += 20
            await asyncio.sleep(0.02)
    for _ in range(TURN_SILENCE_FRAMES):
        await ws.send(HDR.pack(0x01, ts) + bytes(640))
        ts += 20
        await asyncio.sleep(0.02)
    return ts


async def _collect_normal(ws, t0: float, send_done: float, timeout_s: float = 180.0) -> dict[str, Any]:
    reply_start = None
    reply_start_abs = None
    reply_start_count = 0
    reply_start_ids: list[str] = []
    first_audio = None
    first_video = None
    done = None
    last_ts = -1
    audio_frames = 0
    video_frames = 0
    bad_audio = 0
    bad_jpeg = 0
    dims: set[tuple[int, int]] = set()
    frame_times: list[float] = []
    frame_timestamps: list[int] = []
    audio_timestamps: list[int] = []
    audio_arrivals: list[float] = []
    audio_step_anomalies: list[dict[str, Any]] = []
    audio_energy: list[float] = []
    deltas: list[dict[str, Any]] = []
    while True:
        raw = await asyncio.wait_for(ws.recv(), timeout=timeout_s)
        now = time.perf_counter()
        if isinstance(raw, (bytes, bytearray)):
            if len(raw) < 12:
                continue
            ftype, ts = HDR.unpack(raw[:12])
            payload = bytes(raw[12:])
            if ts <= last_ts:
                raise AssertionError(f"timestamp not strictly increasing: {last_ts} -> {ts}")
            last_ts = ts
            frame_times.append(now)
            frame_timestamps.append(ts)
            if first_audio is None:
                if ftype == 0x02:
                    first_audio = now - t0
                elif ftype == 0x03:
                    first_video = now - t0
            if ftype == 0x02:
                audio_frames += 1
                if audio_timestamps:
                    step = ts - audio_timestamps[-1]
                    if step != 20 and len(audio_step_anomalies) < 20:
                        audio_step_anomalies.append(
                            {
                                "frame_index": audio_frames - 1,
                                "prev_ts": audio_timestamps[-1],
                                "ts": ts,
                                "step_ms": step,
                            }
                        )
                audio_timestamps.append(ts)
                audio_arrivals.append(now)
                if len(payload) != 640:
                    bad_audio += 1
                elif payload:
                    samples = struct.unpack("<320h", payload)
                    audio_energy.append(sum(v * v for v in samples) / len(samples))
            elif ftype == 0x03:
                video_frames += 1
                if first_video is None:
                    first_video = now - t0
                if not payload.startswith(b"\xff\xd8\xff"):
                    bad_jpeg += 1
                d = _jpeg_dims(payload)
                if d:
                    dims.add(d)
        else:
            obj = json.loads(raw)
            mtype = obj.get("type")
            if mtype == "reply.start":
                rid = obj.get("reply_id")
                reply_start_count += 1
                if isinstance(rid, str):
                    reply_start_ids.append(rid)
                if reply_start is None:
                    reply_start = now - t0
                    reply_start_abs = now
            elif mtype == "reply.text_delta":
                deltas.append(obj)
            elif mtype == "reply.done":
                done = obj
                done_t = now - t0
                break
            elif mtype == "error":
                raise AssertionError(f"WS error event: {obj}")
    gaps = [(b - a) * 1000 for a, b in zip(frame_times, frame_times[1:])]
    audio_steps = [b - a for a, b in zip(audio_timestamps, audio_timestamps[1:])]
    audio_rms = round(math.sqrt(sum(audio_energy) / len(audio_energy)), 1) if audio_energy else 0.0
    max_audio_step = max(audio_steps) if audio_steps else None
    min_audio_step = min(audio_steps) if audio_steps else None
    audio_offsets: list[float] = []
    if audio_arrivals:
        a0 = audio_arrivals[0]
        t0a = audio_timestamps[0]
        audio_offsets = [
            (a - a0) * 1000.0 - (ts - t0a)
            for a, ts in zip(audio_arrivals, audio_timestamps)
        ]
    def _pct_vals(vals: list[float], q: float) -> float | None:
        if not vals:
            return None
        vs = sorted(vals)
        return round(vs[min(len(vs) - 1, max(0, int(math.ceil(q * len(vs))) - 1))], 2)
    # Slice bursts: pauses > 60ms in frame arrival delimit streamed slices (normal tick is 40ms).
    slices: list[dict[str, Any]] = []
    slice_pauses: list[float] = []
    if frame_times:
        start_i = 0
        for i in range(1, len(frame_times) + 1):
            if i == len(frame_times) or (frame_times[i] - frame_times[i - 1]) * 1000 > 60:
                pause_ms = (
                    round((frame_times[start_i] - frame_times[start_i - 1]) * 1000, 1)
                    if start_i > 0
                    else 0.0
                )
                if start_i > 0:
                    slice_pauses.append(pause_ms)
                slices.append(
                    {
                        "start_s": round(frame_times[start_i] - t0, 3),
                        "frames": i - start_i,
                        "duration_ms": round((frame_times[i - 1] - frame_times[start_i]) * 1000, 1),
                        "pause_ms_before": pause_ms,
                    }
                )
                start_i = i

    return {
        "reply_start_s": round(reply_start, 3) if reply_start is not None else None,
        "reply_start_count": reply_start_count,
        "reply_start_ids": reply_start_ids,
        "reply_start_after_send_s": round(reply_start - send_done, 3)
        if (reply_start is not None and send_done is not None)
        else None,
        "first_audio_s": round(first_audio, 3) if first_audio is not None else None,
        "first_audio_after_reply_start_s": round(first_audio - reply_start, 3)
        if (first_audio is not None and reply_start is not None)
        else None,
        "first_video_s": round(first_video, 3) if first_video is not None else None,
        "first_media_s": round(min(x for x in (first_audio, first_video) if x is not None), 3)
        if (first_audio is not None or first_video is not None)
        else None,
        "total_s": round(done_t, 3),
        "total_after_reply_start_s": round(done_t - reply_start, 3)
        if reply_start is not None
        else None,
        "audio_frames": audio_frames,
        "video_frames": video_frames,
        "audio_rms": audio_rms,
        "audio_timestamp_step_ok": bool(audio_steps) and all(step == 20 for step in audio_steps),
        "audio_step_min_ms": min_audio_step,
        "audio_step_max_ms": max_audio_step,
        "audio_step_anomalies": audio_step_anomalies,
        "audio_offset_vs_media_ms": {
            "p50": _pct_vals(audio_offsets, 0.50),
            "p95": _pct_vals(audio_offsets, 0.95),
            "p99": _pct_vals(audio_offsets, 0.99),
            "max": round(max(audio_offsets), 2) if audio_offsets else None,
            "min": round(min(audio_offsets), 2) if audio_offsets else None,
            "required_lead_ms_for_zero_underrun": round(max(0.0, max(audio_offsets)), 2)
            if audio_offsets
            else None,
            "underruns_with_lead_550ms": sum(1 for x in audio_offsets if x > 550.0),
            "underruns_with_lead_800ms": sum(1 for x in audio_offsets if x > 800.0),
        },
        "audio_duration_matches_frames": bool(
            done and done.get("audio_duration_ms") == audio_frames * 20
        ),
        "bad_audio_frames": bad_audio,
        "bad_jpeg_frames": bad_jpeg,
        "jpeg_dims": [list(d) for d in sorted(dims)],
        "text_deltas": len(deltas),
        "text_final": bool(deltas and deltas[-1].get("is_final") is True),
        "done": done,
        "frame_gap_ms": {
            "median": round(statistics.median(gaps), 1) if gaps else None,
            "p95": round(sorted(gaps)[int(len(gaps) * 0.95)], 1) if gaps else None,
            "max": round(max(gaps), 1) if gaps else None,
        },
        "slices": slices,
        "slice_count": len(slices),
        "slice_pauses_ms": slice_pauses,
    }


async def _collect_interrupt(ws, t0: float, timeout_s: float = 180.0) -> dict[str, Any]:
    reply_start = None
    saw_media = False
    t_interrupt = None
    interrupted = None
    done_after = False
    audio_frames = 0
    video_frames = 0
    deadline = time.perf_counter() + timeout_s
    while interrupted is None:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        now = time.perf_counter()
        if isinstance(raw, (bytes, bytearray)):
            if len(raw) >= 12:
                saw_media = True
                if raw[0] == 0x02:
                    audio_frames += 1
                elif raw[0] == 0x03:
                    video_frames += 1
            if saw_media and t_interrupt is None:
                t_interrupt = time.perf_counter()
                await ws.send(json.dumps({"type": "session.interrupt", "reason": "user_barge_in"}))
        else:
            obj = json.loads(raw)
            mtype = obj.get("type")
            if mtype == "reply.start" and reply_start is None:
                reply_start = now - t0
            elif mtype == "reply.interrupted":
                interrupted = obj
                break
            elif mtype == "reply.done":
                if t_interrupt is None:
                    raise AssertionError(f"reply.done arrived before interrupt: {obj}")
                done_after = True
                break
            elif mtype == "error":
                raise AssertionError(f"WS error event: {obj}")
    if interrupted is None:
        raise AssertionError(
            f"reply.interrupted not received (audio={audio_frames} video={video_frames} t_int={t_interrupt is not None})"
        )
    interrupted_t = time.perf_counter()
    latency_ms = (interrupted_t - t_interrupt) * 1000 if t_interrupt is not None else None
    frames_after = 0
    deadline2 = time.perf_counter() + 1.5
    while time.perf_counter() < deadline2:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=0.3)
        except asyncio.TimeoutError:
            break
        if isinstance(raw, (bytes, bytearray)):
            frames_after += 1
        else:
            obj = json.loads(raw)
            if obj.get("type") == "reply.done":
                done_after = True
    return {
        "reply_start_s": round(reply_start, 3) if reply_start is not None else None,
        "interrupt_latency_ms": round(latency_ms, 1) if latency_ms is not None else None,
        "frames_after": frames_after,
        "done_after": done_after,
        "audio_frames_before": audio_frames,
        "video_frames_before": video_frames,
        "interrupted": interrupted,
    }


LAST_SUMMARY: dict[str, Any] = {}


def _compact_summary(summary: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in summary.items() if k not in ("slices",)}
    for key in ("turn1", "turn2"):
        if isinstance(out.get(key), dict):
            out[key] = {k: v for k, v in out[key].items() if k not in ("slices",)}
    return out


async def main() -> int:
    api_base = os.environ.get("M8_API_BASE", "https://sentiluna.linkling.cn/api/v1").rstrip("/")
    ws_base = _ws_base(api_base)
    email = os.environ.get("M8_USER_EMAIL", "")
    password = os.environ.get("M8_USER_PASSWORD", "")
    persona_id = os.environ.get("M8_PERSONA_ID", "")
    model_id = os.environ.get("M8_MODEL_ID", MODEL_ID_DEFAULT)
    skip_interrupt = os.environ.get("M8_SKIP_INTERRUPT", "") == "1"
    scenario = os.environ.get("M8_SCENARIO", "default").strip() or "default"
    speech_wav = os.environ.get("M8_SPEECH_WAV", "").strip()
    speech_frames = _load_speech_frames(speech_wav) if speech_wav else None
    if not ((email and password) or os.environ.get("M8_ACCESS_TOKEN", "").strip()) or not persona_id:
        print("M8_USER_EMAIL, M8_USER_PASSWORD, M8_PERSONA_ID are required", file=sys.stderr)
        return 2

    summary: dict[str, Any] = {"api_base": api_base, "ws_base": ws_base}
    access_token = os.environ.get("M8_ACCESS_TOKEN", "").strip()
    async with httpx.AsyncClient(base_url=api_base, trust_env=False, timeout=180) as c:
        if access_token:
            token = access_token
            summary["login_s"] = 0.0
            summary["login_reused_token"] = True
        else:
            t = time.perf_counter()
            lr = await c.post("auth/login", json={"email": email, "password": password})
            summary["login_s"] = round(time.perf_counter() - t, 3)
            if lr.status_code != 200:
                raise AssertionError(f"login failed HTTP {lr.status_code}: {lr.text[:160]}")
            token = lr.json()["data"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        async def usage() -> dict[str, Any]:
            r = await c.get("account/summary", headers=headers)
            return r.json()["data"]["usage_today"]

        usage_before = await usage()
        t = time.perf_counter()
        sr = await c.post(
            "sessions",
            headers=headers,
            json={
                "persona_profile_id": persona_id,
                "model_version_id": model_id,
                "interaction_mode": "voice_direct",
                "delivery_type": "realtime_stream",
                "locale": "zh-CN",
            },
        )
        summary["post_sessions_s"] = round(time.perf_counter() - t, 3)
        if sr.status_code != 201:
            raise AssertionError(f"POST /sessions failed HTTP {sr.status_code}: {sr.text[:200]}")
        sdata = sr.json()["data"]
        sid = sdata["id"]
        summary["session_id"] = sid

    t = time.perf_counter()
    ws = await connect(
        f"{ws_base}/ws/v1/sessions/{sid}?token={token}",
        open_timeout=15,
        max_size=16 * 1024 * 1024,
        ping_interval=None,
        proxy=None,
    )
    summary["ws_connect_s"] = round(time.perf_counter() - t, 3)
    try:
        t = time.perf_counter()
        await ws.send(json.dumps({"type": "session.start", "sample_rate": 16000}))
        ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
        summary["start_to_ready_s"] = round(time.perf_counter() - t, 3)
        if ready.get("type") != "session.ready" or ready.get("session_id") != sid:
            raise AssertionError(f"unexpected ready message: {ready}")

        pings: list[float] = []
        for i in range(8):
            t = time.perf_counter()
            await ws.send(json.dumps({"type": "session.ping", "client_time_ms": i}))
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=5)
                if isinstance(raw, str) and json.loads(raw).get("type") == "session.pong":
                    break
            pings.append((time.perf_counter() - t) * 1000)
        summary["ping_rtt_ms"] = {
            "min": round(min(pings), 1),
            "median": round(statistics.median(pings), 1),
            "max": round(max(pings), 1),
        }

        t0 = time.perf_counter()
        next_ts = await _send_turn(ws, 0, speech_frames)
        summary["send_turn_s"] = round(time.perf_counter() - t0, 3)
        normal = await _collect_normal(ws, t0, time.perf_counter() - t0)
        summary["turn1"] = normal
        LAST_SUMMARY.clear(); LAST_SUMMARY.update(summary)
        assert normal["reply_start_s"] is not None
        assert normal["reply_start_count"] == 1, f"duplicate reply.start: {normal['reply_start_ids']}"
        assert normal["audio_frames"] > 0 and normal["video_frames"] > 0, f"frames audio={normal['audio_frames']} video={normal['video_frames']}"
        assert normal["bad_audio_frames"] == 0 and normal["bad_jpeg_frames"] == 0, f"bad frames audio={normal['bad_audio_frames']} jpeg={normal['bad_jpeg_frames']}"
        assert normal["jpeg_dims"] == [[512, 512]], f"jpeg_dims={normal['jpeg_dims']} audio={normal['audio_frames']} video={normal['video_frames']}"
        assert normal["text_final"] is True, f"text_final false deltas={normal.get('text_deltas')}"
        assert normal["done"] and normal["done"]["audio_duration_ms"] > 0, f"done={normal.get('done')}"
        # Content/order regression guards (M8-01 P1-1 class bugs):
        assert normal["audio_rms"] > 50.0, f"reply audio appears silent: rms={normal['audio_rms']}"
        assert normal["audio_timestamp_step_ok"], "audio timestamps must advance by 20ms per frame"
        assert normal["audio_duration_matches_frames"], (
            f"audio_duration_ms={normal['done']['audio_duration_ms']} frames={normal['audio_frames']}"
        )

        async with httpx.AsyncClient(base_url=api_base, trust_env=False, timeout=30) as c:
            headers = {"Authorization": f"Bearer {token}"}
            usage_mid = None
            for _ in range(50):
                r = await c.get("account/summary", headers=headers)
                usage_mid = r.json()["data"]["usage_today"]
                if usage_mid["turns_used"] >= usage_before["turns_used"] + 1:
                    break
                await asyncio.sleep(0.1)
            summary["usage_after_turn1"] = usage_mid
            # Demo account may be shared with other testers: late/concurrent settlement can
            # add extra usage, so require at least our own +1 turn / ceil(duration) seconds.
            assert usage_mid["turns_used"] >= usage_before["turns_used"] + 1, f"usage_before={usage_before} usage_mid={usage_mid}"
            expected_secs = (normal["done"]["audio_duration_ms"] + 999) // 1000
            assert usage_mid["video_seconds_used"] >= usage_before["video_seconds_used"] + expected_secs, f"usage_before={usage_before} usage_mid={usage_mid} expected={expected_secs}"
            summary["usage_delta_turn1"] = {
                "turns": usage_mid["turns_used"] - usage_before["turns_used"],
                "video_seconds": usage_mid["video_seconds_used"] - usage_before["video_seconds_used"],
                "expected_video_seconds": expected_secs,
            }

            if scenario == "two_turn_cooldown":
                # Bridge cooldown: immediately after reply.done, echo-like loud
                # frames for 400ms must NOT trigger a new reply.start.
                echo_started = time.perf_counter()
                echo_ts = next_ts
                for i in range(20):
                    await ws.send(HDR.pack(0x01, echo_ts) + _pcm_tone_frame(i))
                    echo_ts += 20
                    await asyncio.sleep(0.02)
                echo_sent = time.perf_counter() - echo_started
                unexpected: list[dict[str, Any]] = []
                wait_until = time.perf_counter() + 0.9
                while time.perf_counter() < wait_until:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.1)
                    except asyncio.TimeoutError:
                        continue
                    if isinstance(raw, str):
                        obj = json.loads(raw)
                        if obj.get("type") in ("reply.start", "reply.done", "error"):
                            unexpected.append(obj)
                    else:
                        unexpected.append({"type": "binary"})
                summary["cooldown_check"] = {
                    "echo_frames": 20,
                    "echo_send_s": round(echo_sent, 3),
                    "unexpected_events": unexpected,
                    "passed": len(unexpected) == 0,
                }
                assert not unexpected, f"cooldown failed: {unexpected}"

                t0 = time.perf_counter()
                await _send_turn(ws, echo_ts, speech_frames)
                summary["send_turn2_s"] = round(time.perf_counter() - t0, 3)
                normal2 = await _collect_normal(ws, t0, time.perf_counter() - t0)
                summary["turn2"] = normal2
                LAST_SUMMARY.clear(); LAST_SUMMARY.update(summary)
                assert normal2["reply_start_count"] == 1, f"turn2 reply.start count={normal2['reply_start_count']}"
                assert normal2["audio_frames"] > 0 and normal2["video_frames"] > 0
                assert normal2["bad_audio_frames"] == 0 and normal2["bad_jpeg_frames"] == 0
                assert normal2["text_final"] is True
                assert normal2["audio_timestamp_step_ok"] and normal2["audio_duration_matches_frames"]
                # Wait after turn2 done: no auto-triggered extra reply.
                quiet_events: list[dict[str, Any]] = []
                quiet_until = time.perf_counter() + 1.0
                while time.perf_counter() < quiet_until:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.1)
                    except asyncio.TimeoutError:
                        continue
                    if isinstance(raw, str):
                        obj = json.loads(raw)
                        if obj.get("type") in ("reply.start", "reply.done", "error"):
                            quiet_events.append(obj)
                summary["post_turn2_quiet_events"] = quiet_events
                assert not quiet_events, f"unexpected post-turn2 events: {quiet_events}"
                r = await c.get("account/summary", headers=headers)
                usage_after = r.json()["data"]["usage_today"]
                summary["usage_after_turn2"] = usage_after
                assert usage_after["turns_used"] >= usage_before["turns_used"] + 2, (
                    usage_before,
                    usage_after,
                )
            elif not skip_interrupt:
                t0 = time.perf_counter()
                await _send_turn(ws, next_ts, speech_frames)
                summary["send_turn2_s"] = round(time.perf_counter() - t0, 3)
                interrupt = await _collect_interrupt(ws, t0)
                summary["turn2"] = interrupt
                LAST_SUMMARY.clear(); LAST_SUMMARY.update(summary)
                assert interrupt["interrupted"] is not None
                assert interrupt["interrupt_latency_ms"] <= 1000, f"interrupt_latency_ms={interrupt['interrupt_latency_ms']}"
                assert interrupt["frames_after"] == 0 and interrupt["done_after"] is False, f"interrupt={interrupt}"
                await asyncio.sleep(0.5)
                r = await c.get("account/summary", headers=headers)
                usage_after = r.json()["data"]["usage_today"]
                summary["usage_after_interrupt"] = usage_after
                assert usage_after == usage_mid, (usage_after, usage_mid)
        summary["status"] = "PASS"
    finally:
        t = time.perf_counter()
        await ws.close()
        summary["ws_close_s"] = round(time.perf_counter() - t, 3)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "error": f"{type(exc).__name__}: {exc}",
                    "summary": _compact_summary(LAST_SUMMARY),
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(1)
