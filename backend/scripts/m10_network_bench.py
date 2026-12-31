"""M10-02 network jitter benchmark: server-direct vs public wss realtime WS.

Collects every binary 0x02/0x03 frame arrival wall-clock time and media
timestamp during one long reply, then reports:
- frame/tick arrival interval distributions (p50/p95/p99/max),
- cluster counts and interval bucket counts (>40/80/120/200/400ms),
- wall-clock vs media-timestamp drift/offset (network jitter),
- required frontend playout lead buffer and simulated underruns for 80/300/400ms.

Credentials are read only from environment (never printed):
  M10_USER_EMAIL / M10_USER_PASSWORD / M10_PERSONA_ID
Optional:
  M10_API_BASE (default https://sentiluna.linkling.cn/api/v1)
  M10_WS_BASE  (default derived from M10_API_BASE)
  M10_MODEL_ID (default muse-rivus UUID)
  M10_SPEECH_WAV (16-bit PCM WAV; default synthetic 1s tone)
  M10_MAX_SECONDS (hard timeout, default 240)
  M10_RAW_OUT (optional path to write per-frame raw JSON for audit)

Exit 0 + JSON summary on stdout last line; exit 1 on failure.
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
from pathlib import Path
from typing import Any

import httpx
from websockets.asyncio.client import connect

HDR = struct.Struct(">B3xQ")
MODEL_ID_DEFAULT = "1232aafd-84aa-5a11-8eb6-15560a00fcbb"
TURN_AUDIO_FRAMES = 50
TURN_SILENCE_FRAMES = 45


def _pct(sorted_vals: list[float], p: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = min(len(sorted_vals) - 1, max(0, int(math.ceil(p * len(sorted_vals))) - 1))
    return round(sorted_vals[idx], 2)


def _dist(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None, "mean": None}
    s = sorted(vals)
    return {
        "n": len(s),
        "p50": _pct(s, 0.50),
        "p95": _pct(s, 0.95),
        "p99": _pct(s, 0.99),
        "max": round(s[-1], 2),
        "min": round(s[0], 2),
        "mean": round(sum(s) / len(s), 2),
    }


def _bucket_counts(vals: list[float], thresholds=(40, 80, 120, 200, 400)) -> dict[str, int]:
    return {f"gt_{t}ms": sum(1 for v in vals if v > t) for t in thresholds}


def _pcm_tone_frame(index: int) -> bytes:
    return b"".join(
        struct.pack("<h", int(7000 * math.sin(2 * math.pi * 220 * (index * 20 + n) / 1000)))
        for n in range(320)
    )


def _load_speech_frames(path: str) -> list[bytes]:
    with wave.open(path, "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("M10_SPEECH_WAV must be 16-bit PCM")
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


async def _send_turn(ws, start_ts: int, speech_frames: list[bytes] | None) -> int:
    ts = start_ts
    frames = speech_frames or [_pcm_tone_frame(i) for i in range(TURN_AUDIO_FRAMES)]
    for payload in frames:
        await ws.send(HDR.pack(0x01, ts) + payload)
        ts += 20
        await asyncio.sleep(0.02)
    for _ in range(TURN_SILENCE_FRAMES):
        await ws.send(HDR.pack(0x01, ts) + bytes(640))
        ts += 20
        await asyncio.sleep(0.02)
    return ts


async def main() -> int:
    api_base = os.environ.get("M10_API_BASE", "https://sentiluna.linkling.cn/api/v1").rstrip("/")
    parsed = httpx.URL(api_base)
    ws_base = os.environ.get(
        "M10_WS_BASE",
        f"wss://{parsed.netloc}" if parsed.scheme == "https" else f"ws://{parsed.netloc}",
    ).rstrip("/")
    email = os.environ.get("M10_USER_EMAIL", "")
    password = os.environ.get("M10_USER_PASSWORD", "")
    persona = os.environ.get("M10_PERSONA_ID", "")
    model_id = os.environ.get("M10_MODEL_ID", MODEL_ID_DEFAULT)
    speech_path = os.environ.get("M10_SPEECH_WAV", "").strip()
    raw_out = os.environ.get("M10_RAW_OUT", "").strip()
    max_seconds = float(os.environ.get("M10_MAX_SECONDS", "240"))
    if not (email and password and persona):
        print("M10_USER_EMAIL, M10_USER_PASSWORD, M10_PERSONA_ID are required", file=sys.stderr)
        return 2
    speech_frames = _load_speech_frames(speech_path) if speech_path else None

    summary: dict[str, Any] = {"api_base": api_base, "ws_base": ws_base, "speech_wav": bool(speech_path)}
    raw_frames: list[dict[str, Any]] = []
    async with httpx.AsyncClient(base_url=api_base, trust_env=False, timeout=180) as c:
        t = time.perf_counter()
        lr = await c.post("auth/login", json={"email": email, "password": password})
        summary["login_s"] = round(time.perf_counter() - t, 3)
        if lr.status_code != 200:
            raise AssertionError(f"login failed HTTP {lr.status_code}: {lr.text[:160]}")
        token = lr.json()["data"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        t = time.perf_counter()
        sr = await c.post(
            "sessions",
            headers=headers,
            json={
                "persona_profile_id": persona,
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
            raise AssertionError(f"unexpected ready: {ready}")

        t0 = time.perf_counter()
        await _send_turn(ws, 0, speech_frames)
        summary["send_turn_s"] = round(time.perf_counter() - t0, 3)
        reply_start_count = 0
        reply_start_after_send = None
        first_audio_after_reply_start = None
        first_video_after_reply_start = None
        reply_start_abs = None
        audio_frames = 0
        video_frames = 0
        bad_audio = 0
        bad_jpeg = 0
        deltas = 0
        done_obj = None
        last_ts = -1
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=200)
            now = time.perf_counter()
            if isinstance(raw, (bytes, bytearray)):
                if len(raw) < 12:
                    continue
                ftype, ts = HDR.unpack(raw[:12])
                payload = bytes(raw[12:])
                if ts <= last_ts:
                    raise AssertionError(f"timestamp not increasing: {last_ts} -> {ts}")
                last_ts = ts
                if ftype == 0x02:
                    audio_frames += 1
                    if len(payload) != 640:
                        bad_audio += 1
                elif ftype == 0x03:
                    video_frames += 1
                    if not payload.startswith(b"\xff\xd8\xff"):
                        bad_jpeg += 1
                else:
                    continue
                raw_frames.append(
                    {
                        "arrival_ns": time.perf_counter_ns(),
                        "rel_s": round(now - t0, 6),
                        "type": ftype,
                        "ts": ts,
                        "bytes": len(payload),
                    }
                )
                if ftype == 0x02 and first_audio_after_reply_start is None:
                    first_audio_after_reply_start = now - (reply_start_abs or t0)
                if ftype == 0x03 and first_video_after_reply_start is None:
                    first_video_after_reply_start = now - (reply_start_abs or t0)
            else:
                obj = json.loads(raw)
                mtype = obj.get("type")
                if mtype == "reply.start":
                    reply_start_count += 1
                    if reply_start_abs is None:
                        reply_start_abs = now
                        reply_start_after_send = now - (t0 + summary["send_turn_s"])
                elif mtype == "reply.text_delta":
                    deltas += 1
                elif mtype == "reply.done":
                    done_obj = obj
                    break
                elif mtype == "error":
                    raise AssertionError(f"WS error: {obj}")

        summary.update(
            {
                "reply_start_count": reply_start_count,
                "reply_start_after_send_s": round(reply_start_after_send, 3)
                if reply_start_after_send is not None
                else None,
                "first_audio_after_reply_start_s": round(first_audio_after_reply_start, 3)
                if first_audio_after_reply_start is not None
                else None,
                "first_video_after_reply_start_s": round(first_video_after_reply_start, 3)
                if first_video_after_reply_start is not None
                else None,
                "audio_frames": audio_frames,
                "video_frames": video_frames,
                "bad_audio_frames": bad_audio,
                "bad_jpeg_frames": bad_jpeg,
                "text_deltas": deltas,
                "done": done_obj,
                "total_after_reply_start_s": round(time.perf_counter() - reply_start_abs, 3)
                if reply_start_abs is not None
                else None,
            }
        )
    finally:
        try:
            await ws.close()
        except Exception:
            pass

    if raw_out:
        Path(raw_out).write_text(json.dumps(raw_frames, separators=(",", ":")), encoding="utf-8")

    # ---------------- analysis ----------------
    if len(raw_frames) < 10:
        raise AssertionError(f"too few frames: {len(raw_frames)}")
    arr = [f["arrival_ns"] / 1e6 for f in raw_frames]  # ms monotonic-ish perf_counter
    frame_intervals = [arr[i] - arr[i - 1] for i in range(1, len(arr))]

    # Group frames into media ticks by 40ms grid anchored at first audio timestamp.
    first_audio = next((f for f in raw_frames if f["type"] == 0x02), None)
    if first_audio is None:
        raise AssertionError("no audio frames")
    media0 = first_audio["ts"]
    ticks: dict[int, dict[str, Any]] = {}
    audio_items: list[tuple[float, int]] = []
    for f in raw_frames:
        if f["type"] == 0x02:
            audio_items.append((f["arrival_ns"] / 1e6, f["ts"]))
        tick_idx = (f["ts"] - media0) // 40
        entry = ticks.setdefault(
            tick_idx,
            {"tick_base_ts": media0 + tick_idx * 40, "first_arrival": arr[0] if not ticks else None, "ts_seen": []},
        )
        entry["ts_seen"].append(f["ts"])
        if entry["first_arrival"] is None:
            entry["first_arrival"] = f["arrival_ns"] / 1e6
    tick_items = sorted(ticks.values(), key=lambda x: x["tick_base_ts"])
    tick_arr = [t["first_arrival"] for t in tick_items]
    tick_media = [t["tick_base_ts"] for t in tick_items]
    tick_intervals = [tick_arr[i] - tick_arr[i - 1] for i in range(1, len(tick_arr))]
    media_tick_intervals = [tick_media[i] - tick_media[i - 1] for i in range(1, len(tick_media))]
    tick_jitter = [iv - 40.0 for iv in tick_intervals]

    # Audio frame media intervals and arrival offset relative to first audio frame.
    media_audio_intervals = [audio_items[i][1] - audio_items[i - 1][1] for i in range(1, len(audio_items))]
    a0_arr, a0_ts = audio_items[0]
    offsets = [(arr_ms - a0_arr) - (ts - a0_ts) for arr_ms, ts in audio_items]
    # playback underrun simulation with lead buffer L: frame late if offset > L
    def _underruns(lead_ms: float) -> int:
        return sum(1 for off in offsets if off > lead_ms)

    summary["analysis"] = {
        "duration_audio_ms": audio_frames * 20,
        "frame_count": len(raw_frames),
        "tick_count": len(tick_items),
        "media_tick_interval_ms": _dist([float(x) for x in media_tick_intervals]),
        "media_audio_interval_ms": _dist([float(x) for x in media_audio_intervals]),
        "frame_arrival_interval_ms": {
            **_dist(frame_intervals),
            "clusters_gap_gt_60ms": sum(1 for v in frame_intervals if v > 60),
            **_bucket_counts(frame_intervals),
        },
        "tick_arrival_interval_ms": {
            **_dist(tick_intervals),
            "clusters_gap_gt_60ms": sum(1 for v in tick_intervals if v > 60),
            **_bucket_counts(tick_intervals),
        },
        "tick_jitter_vs_40ms": _dist(tick_jitter),
        "audio_offset_vs_media_ms": {
            **_dist(offsets),
            "required_lead_ms_for_zero_underrun": round(max(0.0, max(offsets)), 2),
            "underruns_with_lead_80ms": _underruns(80),
            "underruns_with_lead_300ms": _underruns(300),
            "underruns_with_lead_400ms": _underruns(400),
        },
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(asyncio.wait_for(main(), timeout=float(os.environ.get("M10_MAX_SECONDS", "240")))))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        raise SystemExit(1)
