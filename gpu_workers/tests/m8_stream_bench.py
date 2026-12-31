#!/usr/bin/env python3
"""M8 streaming WS benchmark (run on the GPU host, flashhead env).

Paced mode simulates a real microphone (20ms / 640B uplink frames). Measures:
  - create latency
  - per-turn: reply.start, first 0x02, first 0x03 relative to session.ready / speech end
  - frames, audio bytes, timestamp monotonicity (gaps allowed for underruns), reply.done duration
  - optional session.interrupt check
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import struct
import sys
import time
import uuid
import wave
from pathlib import Path

import httpx
import numpy as np
import websockets

GPU_WORKERS_DIR = Path(__file__).resolve().parents[1]
if str(GPU_WORKERS_DIR) not in sys.path:
    sys.path.insert(0, str(GPU_WORKERS_DIR))

HEADER = struct.Struct(">B3xQ")
DATA_TEST = Path.home() / "data" / "Muse" / "testdata"


def read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path} must be 16kHz mono s16le")
        return w.readframes(w.getnframes())


async def send_audio(ws, pcm: bytes, paced: bool, ts_start: int = 0) -> tuple[int, float]:
    ts = ts_start
    n = 0
    t0 = time.monotonic()
    for i in range(0, len(pcm), 640):
        chunk = pcm[i : i + 640]
        if len(chunk) < 640:
            chunk += b"\x00" * (640 - len(chunk))
        await ws.send(HEADER.pack(0x01, ts) + chunk)
        ts += 20
        n += 1
        if paced:
            target = t0 + n * 0.020
            delay = target - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
    return ts, time.monotonic()


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:18091")
    ap.add_argument("--portrait", default=str(DATA_TEST / "portrait.png"))
    ap.add_argument("--ref-audio", default=str(DATA_TEST / "ref_audio.wav"))
    ap.add_argument("--user-audio", default=str(DATA_TEST / "user_16k.wav"))
    ap.add_argument("--paced", action="store_true")
    ap.add_argument("--turns", type=int, default=1)
    ap.add_argument("--second-session", action="store_true")
    ap.add_argument("--json-out", default="")
    ap.add_argument("--omni-output-dir", default=str(Path.home() / "data" / "Muse" / "runtime" / "omni_out"))
    ap.add_argument("--no-audio-order-check", action="store_true")
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
    client = httpx.Client(base_url=base, trust_env=False, timeout=httpx.Timeout(connect=5, read=200, write=30, pool=5))
    out: dict = {"paced": args.paced, "turns": []}
    try:
        create_s = []
        def create(persona_id: str) -> str:
            t0 = time.time()
            with open(args.portrait, "rb") as pf, open(args.ref_audio, "rb") as rf:
                r = client.post(
                    "/v1/sessions",
                    data={"session_id": str(uuid.uuid4()), "persona_profile_id": persona_id,
                          "locale": "zh-CN", "interaction_mode": "voice_direct"},
                    files={"portrait_file": ("p.png", pf, "image/png"), "ref_audio_file": ("r.wav", rf, "audio/wav")},
                )
            dt = round(time.time() - t0, 3)
            create_s.append(dt)
            if r.status_code != 200:
                raise RuntimeError(f"create failed {r.status_code}: {r.text[:200]}")
            return r.json()["worker_session_id"]

        persona = f"m8-bench-{uuid.uuid4().hex[:8]}"
        wid = create(persona)
        out["create_s"] = create_s[0]
        if args.second_session:
            wid2 = create(persona)
            out["create_second_s"] = create_s[1]
            try:
                client.delete(f"/v1/sessions/{wid2}")
            except Exception:
                pass
        user_pcm = read_wav_pcm(Path(args.user_audio))
        silence = b"\x00" * (640 * 40)  # 800ms

        async with websockets.connect(f"{ws_base}/v1/sessions/{wid}/stream", max_size=8 * 1024 * 1024, ping_interval=None) as ws:
            await ws.send(json.dumps({"type": "session.start", "sample_rate": 16000}))
            ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            t_session = time.monotonic()
            out["ready"] = ready
            for turn_i in range(args.turns):
                ts = 0
                ts, t_speech_sent = await send_audio(ws, user_pcm, args.paced, ts)
                ts, t_silence_sent = await send_audio(ws, silence, args.paced, ts)
                # bridge triggers after 700ms silence; estimate trigger near end of silence
                turn = {"reply_id": None, "reply_start_ms": None, "first_audio_ms": None, "first_video_ms": None,
                        "speech_sent_ms": round((t_speech_sent - t_session) * 1000, 1),
                        "silence_sent_ms": round((t_silence_sent - t_session) * 1000, 1),
                        "audio_frames": 0, "video_frames": 0, "audio_bytes": 0, "video_bytes": 0,
                        "text": "", "text_final": False, "done": False, "done_ms": None,
                        "audio_duration_ms": None, "timestamps_monotonic": True, "last_ts": -1,
                        "first_ts": None, "jpeg_ok": 0, "jpeg_bad": 0, "gaps_gt_40": 0,
                        "last_audio_ts": None, "audio_ts_step_bad": 0}
                audio_chunks = bytearray()
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline:
                    msg = await asyncio.wait_for(ws.recv(), timeout=180)
                    now_ms = round((time.monotonic() - t_session) * 1000, 1)
                    if isinstance(msg, bytes):
                        ftype, fts = HEADER.unpack(msg[:12])
                        payload = msg[12:]
                        if turn["first_ts"] is None:
                            turn["first_ts"] = fts
                        if fts < turn["last_ts"] if turn["last_ts"] >= 0 else False:
                            turn["timestamps_monotonic"] = False
                        if turn["last_ts"] >= 0 and fts - turn["last_ts"] > 40:
                            turn["gaps_gt_40"] += 1
                        turn["last_ts"] = fts
                        if ftype == 0x02:
                            turn["audio_frames"] += 1
                            turn["audio_bytes"] += len(payload)
                            audio_chunks.extend(payload)
                            if turn["last_audio_ts"] is not None and fts != turn["last_audio_ts"] + 20:
                                turn["audio_ts_step_bad"] += 1
                            turn["last_audio_ts"] = fts
                            if turn["first_audio_ms"] is None:
                                turn["first_audio_ms"] = now_ms
                        elif ftype == 0x03:
                            turn["video_frames"] += 1
                            turn["video_bytes"] += len(payload)
                            if turn["first_video_ms"] is None:
                                turn["first_video_ms"] = now_ms
                            try:
                                from PIL import Image
                                im = Image.open(io.BytesIO(payload)); im.load()
                                if im.size == (512, 512):
                                    turn["jpeg_ok"] += 1
                                else:
                                    turn["jpeg_bad"] += 1
                            except Exception:
                                turn["jpeg_bad"] += 1
                    else:
                        ev = json.loads(msg)
                        mtype = ev.get("type")
                        if mtype == "reply.start":
                            turn["reply_id"] = ev.get("reply_id")
                            turn["reply_start_ms"] = now_ms
                        elif mtype == "reply.text_delta" and ev.get("reply_id") == turn["reply_id"]:
                            turn["text"] += ev.get("delta", "")
                            if ev.get("is_final"):
                                turn["text_final"] = True
                        elif mtype == "reply.done" and ev.get("reply_id") == turn["reply_id"]:
                            turn["done"] = True
                            turn["done_ms"] = now_ms
                            turn["audio_duration_ms"] = ev.get("audio_duration_ms")
                            break
                        elif mtype == "error":
                            turn["error"] = ev
                            break
                if turn["reply_start_ms"] is not None and turn["first_audio_ms"] is not None:
                    turn["first_audio_after_reply_start_ms"] = round(turn["first_audio_ms"] - turn["reply_start_ms"], 1)
                if turn["speech_sent_ms"] is not None and turn["first_audio_ms"] is not None:
                    turn["first_audio_after_speech_ms"] = round(turn["first_audio_ms"] - turn["speech_sent_ms"], 1)
                if not args.no_audio_order_check:
                    try:
                        from services.session_bridge.audio_utils import pad_or_trim, read_wav_s16, resample_pcm16
                        from services.session_bridge.wav_stream import wav_index

                        omni_root = Path(args.omni_output_dir)
                        dirs = [d for d in omni_root.glob("round_*/tts_wav") if any(d.glob("wav_*.wav"))]
                        if dirs:
                            active = max(dirs, key=lambda d: max(p.stat().st_mtime for p in d.glob("wav_*.wav")))
                            files = sorted(active.glob("wav_*.wav"), key=wav_index)
                            parts = []
                            for wp in files:
                                r, pcm = read_wav_s16(wp)
                                if r != 16000:
                                    pcm = resample_pcm16(pcm, r, 16000)
                                parts.append(pcm)
                            expected_pcm = pad_or_trim(np.concatenate(parts), turn["video_frames"] * 640)
                            expected = expected_pcm.astype("<i2").tobytes()
                            turn["audio_order_match"] = bytes(audio_chunks) == expected
                            turn["audio_wav_files"] = len(files)
                            turn["audio_wav_indices"] = [wav_index(p) for p in files]
                        else:
                            turn["audio_order_match"] = None
                    except Exception as exc:  # noqa: BLE001
                        turn["audio_order_match"] = False
                        turn["audio_order_error"] = f"{type(exc).__name__}: {exc}"
                else:
                    turn["audio_order_match"] = None
                turn["text_preview"] = turn["text"][:60]
                out["turns"].append(turn)
                print(f"turn {turn_i}: {json.dumps({k: turn.get(k) for k in ['reply_start_ms','first_audio_ms','first_audio_after_reply_start_ms','first_audio_after_speech_ms','audio_frames','video_frames','audio_bytes','video_bytes','audio_duration_ms','done_ms','text_final','timestamps_monotonic','gaps_gt_40','jpeg_ok','jpeg_bad','audio_ts_step_bad','audio_order_match','audio_wav_files','audio_wav_indices']}, ensure_ascii=False)}", flush=True)
            await ws.close()
        try:
            client.delete(f"/v1/sessions/{wid}")
        except Exception:
            pass
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        ok = all(
            t.get("done") and t.get("video_frames", 0) > 0 and t.get("audio_frames") == 2 * t.get("video_frames", 0)
            and t.get("audio_bytes") == t.get("video_frames", 0) * 1280
            and t.get("audio_duration_ms") == t.get("video_frames", 0) * 40
            and t.get("timestamps_monotonic") and t.get("jpeg_bad") == 0 and not t.get("error")
            and t.get("audio_ts_step_bad") == 0
            and t.get("text_final") is True and len(t.get("text", "")) > 0
            and (args.no_audio_order_check or t.get("audio_order_match") is True)
            for t in out["turns"]
        )
        out["ok"] = bool(ok)
        print(json.dumps({k: out[k] for k in out if k != "turns"}, ensure_ascii=False))
        return 0 if ok else 1
    except Exception as exc:
        print(json.dumps({"exception": f"{type(exc).__name__}: {exc}", "out": out}, ensure_ascii=False, indent=2))
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
