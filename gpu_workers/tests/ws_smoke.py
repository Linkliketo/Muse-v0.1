#!/usr/bin/env python3
"""M3 WS internal-stream smoke test (run on node-3 inside the flashhead env).

Tests:
  1. HTTP POST /v1/sessions to create a worker session (portrait + ref audio).
  2. WS /v1/sessions/{worker_session_id}/stream: session.start -> session.ready;
     stream user audio as 0x01 frames + 800ms silence (VAD >=700ms triggers turn);
     collect reply.start / reply.text_delta / 0x02 PCM / 0x03 JPEG / reply.done.
  3. Second turn: after reply.start and first frame, send session.interrupt; verify
     reply.interrupted arrives quickly and no further frames/reply.done for that reply.
  4. Close WS and DELETE the worker session.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import struct
import sys
import time
import uuid
import wave
from pathlib import Path

DATA_ROOT = Path.home() / "data" / "Muse" / "testdata"

import httpx
import websockets

HEADER = struct.Struct(">B3xQ")


def read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path} must be 16kHz mono s16le")
        return w.readframes(w.getnframes())


async def send_pcm(ws, pcm: bytes, start_ts_ms: int = 0) -> int:
    ts = start_ts_ms
    for i in range(0, len(pcm), 640):
        chunk = pcm[i : i + 640]
        if len(chunk) < 640:
            chunk = chunk + b"\x00" * (640 - len(chunk))
        await ws.send(HEADER.pack(0x01, ts) + chunk)
        ts += 20
    return ts


async def send_silence(ws, ts_ms: int, ms: int = 800) -> int:
    for _ in range(ms // 20):
        await ws.send(HEADER.pack(0x01, ts_ms) + b"\x00" * 640)
        ts_ms += 20
    return ts_ms


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:18091")
    ap.add_argument("--portrait", default=str(DATA_ROOT / "portrait.png"))
    ap.add_argument("--ref-audio", default=str(DATA_ROOT / "ref_audio.wav"))
    ap.add_argument("--user-audio", default=str(DATA_ROOT / "user_16k.wav"))
    ap.add_argument("--user-audio-2", default=str(DATA_ROOT / "user_16k_2.wav"))
    ap.add_argument("--save-jpeg", default="")
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
    result: dict = {}

    client = httpx.Client(base_url=base, trust_env=False, timeout=httpx.Timeout(connect=5, read=180, write=30, pool=5))
    try:
        t0 = time.time()
        with open(args.portrait, "rb") as pf, open(args.ref_audio, "rb") as rf:
            r = client.post(
                "/v1/sessions",
                data={
                    "session_id": str(uuid.uuid4()),
                    "persona_profile_id": str(uuid.uuid4()),
                    "locale": "zh-CN",
                    "interaction_mode": "voice_direct",
                },
                files={
                    "portrait_file": ("portrait.png", pf, "image/png"),
                    "ref_audio_file": ("ref_audio.wav", rf, "audio/wav"),
                },
            )
        result["create_status"] = r.status_code
        result["create_s"] = round(time.time() - t0, 2)
        if r.status_code != 200:
            print(json.dumps({"error": "create failed", "body": r.text[:300], "result": result}, ensure_ascii=False))
            return 1
        wid = r.json()["worker_session_id"]
        result["worker_session_id"] = wid
        print(f"session created worker={wid} in {result['create_s']}s", flush=True)

        ws_url = f"{ws_base}/v1/sessions/{wid}/stream"
        user_pcm = read_wav_pcm(Path(args.user_audio))
        user_pcm2 = read_wav_pcm(Path(args.user_audio_2))

        async with websockets.connect(ws_url, max_size=4 * 1024 * 1024, ping_interval=None) as ws:
            await ws.send(json.dumps({"type": "session.start", "sample_rate": 16000}))
            ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            result["ready"] = ready
            if ready.get("type") != "session.ready":
                print(json.dumps({"error": "no session.ready", "ready": ready}, ensure_ascii=False))
                return 1
            t_session = time.monotonic()
            print(f"session.ready: {ready}", flush=True)

            # ping/pong
            await ws.send(json.dumps({"type": "session.ping", "client_time_ms": 12345}))
            # first message after ping should be pong (unless reply started); read until pong
            pong_ok = False
            for _ in range(3):
                msg = await asyncio.wait_for(ws.recv(), timeout=3)
                if isinstance(msg, str):
                    ev = json.loads(msg)
                    if ev.get("type") == "session.pong":
                        pong_ok = ev.get("client_time_ms") == 12345
                        break
            result["pong_ok"] = pong_ok

            # ---- Turn 1: normal reply ----
            ts = await send_pcm(ws, user_pcm, 0)
            ts = await send_silence(ws, ts, 800)
            turn1 = {
                "reply_id": None,
                "reply_start_ms": None,
                "first_audio_ms": None,
                "first_video_ms": None,
                "audio_frames": 0,
                "video_frames": 0,
                "text": "",
                "text_final": False,
                "done": False,
                "audio_duration_ms": None,
                "timestamps_strictly_increasing": True,
                "last_ts": -1,
                "first_timestamp": None,
                "bad_timestamps": 0,
            }
            first_jpeg = None
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                msg = await asyncio.wait_for(ws.recv(), timeout=120)
                now_ms = int((time.monotonic() - t_session) * 1000)
                if isinstance(msg, bytes):
                    if len(msg) < 12:
                        continue
                    ftype, ts_ms = HEADER.unpack(msg[:12])
                    payload = msg[12:]
                    if ts_ms <= turn1["last_ts"]:
                        turn1["timestamps_strictly_increasing"] = False
                        turn1["bad_timestamps"] += 1
                    turn1["last_ts"] = ts_ms
                    if turn1["first_timestamp"] is None:
                        turn1["first_timestamp"] = ts_ms
                    if ftype == 0x02:
                        turn1["audio_frames"] += 1
                        if turn1["first_audio_ms"] is None:
                            turn1["first_audio_ms"] = now_ms
                    elif ftype == 0x03:
                        turn1["video_frames"] += 1
                        if turn1["first_video_ms"] is None:
                            turn1["first_video_ms"] = now_ms
                            first_jpeg = payload
                    else:
                        turn1.setdefault("unexpected_frame_types", []).append(ftype)
                else:
                    ev = json.loads(msg)
                    mtype = ev.get("type")
                    if mtype == "reply.start":
                        turn1["reply_id"] = ev.get("reply_id")
                        turn1["reply_start_ms"] = now_ms
                    elif mtype == "reply.text_delta" and ev.get("reply_id") == turn1["reply_id"]:
                        turn1["text"] += ev.get("delta", "")
                        if ev.get("is_final"):
                            turn1["text_final"] = True
                    elif mtype == "reply.done" and ev.get("reply_id") == turn1["reply_id"]:
                        turn1["done"] = True
                        turn1["audio_duration_ms"] = ev.get("audio_duration_ms")
                        turn1["done_ms"] = now_ms
                        break
                    elif mtype == "reply.interrupted":
                        turn1["interrupted_unexpected"] = ev
                    elif mtype == "error":
                        turn1["error"] = ev
                        break
            turn1["total_ms"] = int((time.monotonic() - t_session) * 1000)
            result["turn1"] = turn1
            if args.save_jpeg and first_jpeg:
                Path(args.save_jpeg).write_bytes(first_jpeg)
                try:
                    from PIL import Image
                    import io
                    img = Image.open(io.BytesIO(first_jpeg))
                    turn1["jpeg_size"] = list(img.size)
                    turn1["jpeg_format"] = img.format
                except Exception as exc:
                    turn1["jpeg_check_error"] = str(exc)
            print(
                "turn1: done={done} reply_id={rid} text_len={tl} audio_frames={af} video_frames={vf} "
                "dur_ms={dur} start_ms={rs} first_audio_ms={fa} first_video_ms={fv} total_ms={tm} mono={mono}".format(
                    done=turn1["done"],
                    rid=turn1["reply_id"],
                    tl=len(turn1["text"]),
                    af=turn1["audio_frames"],
                    vf=turn1["video_frames"],
                    dur=turn1.get("audio_duration_ms"),
                    rs=turn1["reply_start_ms"],
                    fa=turn1["first_audio_ms"],
                    fv=turn1["first_video_ms"],
                    tm=turn1["total_ms"],
                    mono=turn1["timestamps_strictly_increasing"],
                ),
                flush=True,
            )
            result["turn1_preview"] = turn1["text"][:80]

            # ---- Turn 2: interrupt during downlink ----
            ts2 = await send_pcm(ws, user_pcm2, 0)
            await send_silence(ws, ts2, 800)
            turn2 = {"reply_id": None, "reply_start_ms": None, "frames_before_interrupt": 0, "video_before": 0}
            interrupt_sent_at = None
            interrupted_at = None
            frames_after_interrupt = 0
            done_after_interrupt = False
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                msg = await asyncio.wait_for(ws.recv(), timeout=120)
                now_ms = int((time.monotonic() - t_session) * 1000)
                if isinstance(msg, bytes):
                    if interrupt_sent_at is None:
                        turn2["frames_before_interrupt"] += 1
                        if msg[0] == 0x03:
                            turn2["video_before"] += 1
                        # wait until a few frames have been delivered, then interrupt
                        if turn2["frames_before_interrupt"] >= 4:
                            await ws.send(json.dumps({"type": "session.interrupt", "reason": "user_barge_in"}))
                            interrupt_sent_at = time.monotonic()
                    # bytes received before reply.interrupted are in-flight (sent before bridge
                    # processed the interrupt) and are not counted as post-interrupt frames.
                elif isinstance(msg, str):
                    ev = json.loads(msg)
                    mtype = ev.get("type")
                    if mtype == "reply.start":
                        turn2["reply_id"] = ev.get("reply_id")
                        turn2["reply_start_ms"] = now_ms
                    elif mtype == "reply.interrupted":
                        interrupted_at = time.monotonic()
                        turn2["interrupted_reply_id"] = ev.get("reply_id")
                        break
                    elif mtype == "reply.done":
                        turn2["unexpected_done"] = ev
                    elif mtype == "error":
                        turn2["error"] = ev
                        break
            # listen 1.2s after interrupted for any late frames / reply.done for that reply
            late_deadline = time.monotonic() + 1.2
            while time.monotonic() < late_deadline:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=0.3)
                except asyncio.TimeoutError:
                    continue
                except Exception:
                    break
                if isinstance(msg, bytes):
                    frames_after_interrupt += 1
                else:
                    ev = json.loads(msg)
                    if ev.get("type") == "reply.done" and ev.get("reply_id") == turn2["reply_id"]:
                        done_after_interrupt = True
            turn2["frames_after_interrupt"] = frames_after_interrupt
            turn2["done_after_interrupt"] = done_after_interrupt
            if interrupt_sent_at and interrupted_at:
                turn2["interrupt_to_interrupted_ms"] = round((interrupted_at - interrupt_sent_at) * 1000, 1)
            turn2["interrupted_same_reply"] = turn2.get("interrupted_reply_id") == turn2["reply_id"]
            result["turn2_interrupt"] = turn2
            print(f"turn2 interrupt: {json.dumps(turn2, ensure_ascii=False)}", flush=True)

            # close ws normally
            await ws.close()

        # DELETE session (best effort)
        dr = client.delete(f"/v1/sessions/{wid}")
        result["delete_status"] = dr.status_code
    except Exception as exc:
        result["exception"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    finally:
        client.close()

    print(json.dumps(result, ensure_ascii=False, indent=2))
    ok = (
        result.get("ready", {}).get("type") == "session.ready"
        and result.get("turn1", {}).get("done") is True
        and result.get("turn1", {}).get("audio_frames", 0) > 0
        and result.get("turn1", {}).get("video_frames", 0) > 0
        and result.get("turn1", {}).get("timestamps_strictly_increasing") is True
        and result.get("turn2_interrupt", {}).get("interrupted_same_reply") is True
        and result.get("turn2_interrupt", {}).get("interrupt_to_interrupted_ms", 9999) <= 1000
        and result.get("turn2_interrupt", {}).get("frames_after_interrupt", 0) == 0
        and result.get("turn2_interrupt", {}).get("done_after_interrupt") is False
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
