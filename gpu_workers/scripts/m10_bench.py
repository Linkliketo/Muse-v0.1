#!/usr/bin/env python3
"""M10-01 live benchmark for Muse session bridge (run on node-3 in flashhead env).

Collects:
  - client WS timing: reply start/first frame/total, audio/video frames, media timestamp
    step distributions, wall-clock arrival gaps (>40/80/120/200/400ms counts/max);
  - bridge profile (bridge.log `m8.profile` lines) matched by reply_id: create/omni init,
    prefill, decode first token/all/token intervals, TTS wav arrivals/intervals,
    FlashHead slice total + embedding/pipeline, watermark/JPEG, sender tick/jitter/
    underruns/late wake/send ms/prebuffer;
  - FlashHead internal per-slice stages parsed from bridge stdout `[generate] ...` lines:
    DiT denoise steps, VAE decode, color correction + motion encode (post), residual.

Example:
  python scripts/m10_bench.py --paced --user-audios \
    $HOME/data/Muse/testdata/m10_long_16k.wav,$HOME/data/Muse/testdata/user_16k_2.wav \
    --json-out $HOME/data/Muse/logs/m10_bench.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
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
DEFAULT_LOG = Path.home() / "data" / "Muse" / "logs" / "bridge.log"


def read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path} must be 16kHz mono s16le")
        return w.readframes(w.getnframes())


def summary(values: list[float]) -> dict:
    if not values:
        return {"count": 0}
    s = sorted(float(v) for v in values)
    n = len(s)

    def pct(q: float) -> float:
        idx = min(n - 1, max(0, int(round((n - 1) * q))))
        return round(s[idx], 2)

    return {
        "count": n,
        "min": round(s[0], 2),
        "p50": pct(0.5),
        "p95": pct(0.95),
        "max": round(s[-1], 2),
        "mean": round(sum(s) / n, 2),
        "sum": round(sum(s), 2),
    }


async def send_pcm_paced(ws, pcm: bytes, ts_start: int = 0) -> int:
    ts = ts_start
    t0 = time.monotonic()
    n = 0
    for i in range(0, len(pcm), 640):
        chunk = pcm[i : i + 640].ljust(640, b"\x00")
        await ws.send(HEADER.pack(0x01, ts) + chunk)
        ts += 20
        n += 1
        target = t0 + n * 0.020
        delay = target - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
    return ts


async def send_silence(ws, ts_start: int, frames: int = 45) -> int:
    ts = ts_start
    t0 = time.monotonic()
    for i in range(frames):
        await ws.send(HEADER.pack(0x01, ts) + b"\x00" * 640)
        ts += 20
        target = t0 + (i + 1) * 0.020
        delay = target - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
    return ts


def parse_generate_blocks(text: str) -> list[dict]:
    """Parse bridge stdout `[generate]` lines into per-slice internal timings."""
    blocks: list[dict] = []
    cur = {"denoise_steps_ms": [], "vae_decode_ms": None, "color_ms": None, "motion_encode_ms": None}
    for line in text.splitlines():
        if "[generate] model denoise per step:" in line:
            try:
                val = float(line.split(":", 1)[1].strip().rstrip("s")) * 1000.0
                cur["denoise_steps_ms"].append(round(val, 1))
            except ValueError:
                pass
        elif "[generate] decode video frames:" in line:
            try:
                cur["vae_decode_ms"] = round(float(line.split(":", 1)[1].strip().rstrip("s")) * 1000.0, 1)
            except ValueError:
                pass
        elif "[generate] color correction:" in line:
            try:
                cur["color_ms"] = round(float(line.split(":", 1)[1].strip().rstrip("s")) * 1000.0, 1)
            except ValueError:
                pass
        elif "[generate] encode motion frames:" in line:
            try:
                cur["motion_encode_ms"] = round(float(line.split(":", 1)[1].strip().rstrip("s")) * 1000.0, 1)
            except ValueError:
                pass
            if cur["denoise_steps_ms"]:
                blocks.append(
                    {
                        "dit_ms": round(sum(cur["denoise_steps_ms"]), 1),
                        "denoise_steps_ms": cur["denoise_steps_ms"],
                        "vae_decode_ms": cur["vae_decode_ms"],
                        "color_ms": cur["color_ms"],
                        "motion_encode_ms": cur["motion_encode_ms"],
                    }
                )
            cur = {"denoise_steps_ms": [], "vae_decode_ms": None, "color_ms": None, "motion_encode_ms": None}
    return blocks


def parse_bridge_log(log_path: Path, offset: int, reply_id: str) -> dict:
    try:
        with log_path.open("rb") as f:
            f.seek(offset)
            text = f.read().decode("utf-8", errors="replace")
    except OSError as exc:
        return {"error": f"cannot read bridge log: {exc}"}
    out: dict = {"vad_trigger": None, "producer": None, "sender": None}
    for line in text.splitlines():
        if "m8.profile" not in line:
            continue
        idx = line.find("m8.profile ")
        if idx < 0:
            continue
        try:
            obj = json.loads(line[idx + len("m8.profile ") :])
        except Exception:
            continue
        if obj.get("reply_id") != reply_id:
            continue
        stage = obj.get("stage")
        if stage == "vad_trigger":
            out["vad_trigger"] = obj
        elif stage == "ws_turn_producer":
            out["producer"] = obj
        elif stage == "ws_turn_sender":
            out["sender"] = obj
    out["generate_blocks"] = parse_generate_blocks(text)
    return out


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:18091")
    ap.add_argument("--portrait", default=str(DATA_TEST / "portrait.png"))
    ap.add_argument("--ref-audio", default=str(DATA_TEST / "ref_audio.wav"))
    ap.add_argument("--user-audios", default="")
    ap.add_argument("--paced", action="store_true", default=True)
    ap.add_argument("--json-out", default="")
    ap.add_argument("--bridge-log", default=str(DEFAULT_LOG))
    ap.add_argument("--create-retry-seconds", type=float, default=180.0)
    args = ap.parse_args()
    if args.user_audios:
        user_audios = [Path(x.strip()) for x in args.user_audios.split(",") if x.strip()]
    else:
        long_prompt = DATA_TEST / "m10_long_16k.wav"
        if not long_prompt.exists():
            long_prompt = DATA_TEST / "user_16k.wav"
        user_audios = [long_prompt, DATA_TEST / "user_16k_2.wav"]
    bridge_log = Path(args.bridge_log)
    base = args.base_url.rstrip("/")
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
    client = httpx.Client(base_url=base, trust_env=False, timeout=httpx.Timeout(connect=5, read=300, write=30, pool=5))
    result: dict = {"turns": [], "user_audios": [str(p) for p in user_audios]}
    try:
        t_create0 = time.time()
        deadline = time.time() + args.create_retry_seconds
        wid = None
        while time.time() < deadline:
            with open(args.portrait, "rb") as pf, open(args.ref_audio, "rb") as rf:
                r = client.post(
                    "/v1/sessions",
                    data={
                        "session_id": str(uuid.uuid4()),
                        "persona_profile_id": f"m10-bench-{uuid.uuid4().hex[:8]}",
                        "locale": "zh-CN",
                        "interaction_mode": "voice_direct",
                    },
                    files={"portrait_file": ("p.png", pf, "image/png"), "ref_audio_file": ("r.wav", rf, "audio/wav")},
                )
            if r.status_code == 200:
                wid = r.json()["worker_session_id"]
                break
            if r.status_code == 503 and "QUEUE_BUSY" in r.text:
                await asyncio.sleep(2)
                continue
            raise RuntimeError(f"create failed {r.status_code}: {r.text[:200]}")
        if wid is None:
            raise RuntimeError("create kept returning QUEUE_BUSY")
        result["create_s"] = round(time.time() - t_create0, 3)
        result["worker_session_id"] = wid
        print(f"created {wid} in {result['create_s']}s", flush=True)

        async with websockets.connect(f"{ws_base}/v1/sessions/{wid}/stream", max_size=16 * 1024 * 1024, ping_interval=None) as ws:
            await ws.send(json.dumps({"type": "session.start", "sample_rate": 16000}))
            ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            result["ready"] = ready
            t_session = time.monotonic()
            prev_done_mono = None
            for ti, audio_path in enumerate(user_audios):
                pcm = read_wav_pcm(audio_path)
                log_offset = bridge_log.stat().st_size if bridge_log.exists() else 0
                t_send_start = time.monotonic()
                ts = await send_pcm_paced(ws, pcm, 0)
                ts = await send_silence(ws, ts, 45)
                t_send_end = time.monotonic()
                turn = {
                    "index": ti,
                    "audio_file": audio_path.name,
                    "input_audio_s": round(len(pcm) / 32000.0, 2),
                    "send_ms": round((t_send_end - t_send_start) * 1000.0, 1),
                    "reply_id": None,
                    "reply_start_ms": None,
                    "idle_before_ms": (round((t_send_end - prev_done_mono) * 1000.0, 1) if prev_done_mono else None),
                    "first_audio_a": None,
                    "first_video_a": None,
                    "audio_frames": 0,
                    "video_frames": 0,
                    "audio_duration_ms": None,
                    "done_ms": None,
                    "text": "",
                    "text_final": False,
                    "error": None,
                    "audio_arrivals": [],
                    "audio_ts": [],
                    "video_arrivals": [],
                    "video_ts": [],
                }
                deadline = time.monotonic() + 420.0
                while time.monotonic() < deadline:
                    msg = await asyncio.wait_for(ws.recv(), timeout=420)
                    now_ms = round((time.monotonic() - t_session) * 1000.0, 1)
                    if isinstance(msg, bytes):
                        ftype, fts = HEADER.unpack(msg[:12])
                        payload = msg[12:]
                        if ftype == 0x02:
                            turn["audio_frames"] += 1
                            turn["audio_arrivals"].append(now_ms)
                            turn["audio_ts"].append(fts)
                            turn["audio_bytes"] = turn.get("audio_bytes", 0) + len(payload)
                            if turn["first_audio_a"] is None:
                                turn["first_audio_a"] = now_ms
                        elif ftype == 0x03:
                            turn["video_frames"] += 1
                            turn["video_arrivals"].append(now_ms)
                            turn["video_ts"].append(fts)
                            if turn["first_video_a"] is None:
                                turn["first_video_a"] = now_ms
                    else:
                        ev = json.loads(msg)
                        mt = ev.get("type")
                        if mt == "reply.start":
                            turn["reply_id"] = ev.get("reply_id")
                            turn["reply_start_ms"] = now_ms
                        elif mt == "reply.text_delta" and ev.get("reply_id") == turn["reply_id"]:
                            turn["text"] += ev.get("delta", "")
                            if ev.get("is_final"):
                                turn["text_final"] = True
                        elif mt == "reply.done" and ev.get("reply_id") == turn["reply_id"]:
                            turn["done_ms"] = now_ms
                            turn["audio_duration_ms"] = ev.get("audio_duration_ms")
                            prev_done_mono = time.monotonic()
                            break
                        elif mt == "error":
                            turn["error"] = ev
                            prev_done_mono = time.monotonic()
                            break
                if turn["reply_start_ms"] is not None:
                    rs = turn["reply_start_ms"]
                    turn["first_audio_after_reply_start_ms"] = (
                        round(turn["first_audio_a"] - rs, 1) if turn["first_audio_a"] is not None else None
                    )
                    turn["first_video_after_reply_start_ms"] = (
                        round(turn["first_video_a"] - rs, 1) if turn["first_video_a"] is not None else None
                    )
                    turn["turn_total_after_reply_start_ms"] = (
                        round(turn["done_ms"] - rs, 1) if turn["done_ms"] is not None else None
                    )
                    turn["first_audio_after_send_end_ms"] = round(turn["first_audio_a"] - (t_send_end - t_session) * 1000.0, 1) if turn["first_audio_a"] is not None else None
                # client intervals
                a_arr = turn.pop("audio_arrivals")
                a_ts = turn.pop("audio_ts")
                v_arr = turn.pop("video_arrivals")
                v_ts = turn.pop("video_ts")
                a_gaps = [round(a_arr[i] - a_arr[i - 1], 1) for i in range(1, len(a_arr))]
                a_ts_steps = [a_ts[i] - a_ts[i - 1] for i in range(1, len(a_ts))]
                v_gaps = [round(v_arr[i] - v_arr[i - 1], 1) for i in range(1, len(v_arr))]
                v_ts_steps = [v_ts[i] - v_ts[i - 1] for i in range(1, len(v_ts))]
                turn["audio_arrival_gap"] = summary(a_gaps)
                turn["audio_arrival_gap_gt"] = {str(th): sum(1 for x in a_gaps if x > th) for th in (40, 80, 120, 200, 400)}
                turn["audio_ts_step"] = summary(a_ts_steps)
                turn["audio_ts_step_bad"] = sum(1 for x in a_ts_steps if x != 20)
                turn["video_arrival_gap"] = summary(v_gaps)
                turn["video_arrival_gap_gt"] = {str(th): sum(1 for x in v_gaps if x > th) for th in (40, 80, 120, 200, 400)}
                turn["video_ts_step"] = summary(v_ts_steps)
                turn["video_ts_step_bad"] = sum(1 for x in v_ts_steps if x != 40)
                turn["media_ts_span_ms"] = (a_ts[-1] - a_ts[0]) if a_ts else None
                turn["length_frames"] = turn["video_frames"]
                turn["length_audio_s"] = round(turn["audio_duration_ms"] / 1000.0, 2) if turn["audio_duration_ms"] else None
                # bridge log
                blog = parse_bridge_log(bridge_log, log_offset, turn["reply_id"] or "") if turn["reply_id"] else {}
                turn["bridge"] = blog
                prod = blog.get("producer") or {}
                send = blog.get("sender") or {}
                blocks = blog.get("generate_blocks") or []
                # stage summaries from producer
                turn["stages"] = {
                    "prefill_ms": prod.get("prefill_ms"),
                    "first_wav_ms": prod.get("first_wav_ms"),
                    "first_slice_gen_done_ms": prod.get("first_slice_gen_done_ms"),
                    "slice_count": prod.get("slices"),
                    "slice_ms": summary(prod.get("slice_ms") or []),
                    "slice_embedding_ms": summary(prod.get("slice_embedding_ms") or []),
                    "slice_pipeline_ms": summary(prod.get("slice_pipeline_ms") or []),
                    "watermark_ms": summary(prod.get("watermark_ms") or []),
                    "jpeg_ms": summary(prod.get("jpeg_ms") or []),
                    "tts_wav_arrival_ms": summary(prod.get("tts_wav_arrivals_ms") or []),
                    "tts_wav_intervals_ms": summary(prod.get("tts_wav_intervals_ms") or []),
                    "decode_first_token_ms": prod.get("decode_first_token_ms"),
                    "decode_start_ms": prod.get("decode_start_ms"),
                    "decode_end_ms": prod.get("decode_end_ms"),
                    "decode_total_ms": prod.get("decode_total_ms"),
                    "decode_first_token_after_decode_start_ms": (
                        round(prod["decode_first_token_ms"] - prod["decode_start_ms"], 1)
                        if prod.get("decode_first_token_ms") is not None and prod.get("decode_start_ms") is not None
                        else None
                    ),
                    "text_token_intervals_ms": summary(prod.get("text_token_intervals_ms") or []),
                    "text_token_count": prod.get("text_token_count"),
                    "producer_done_ms": prod.get("done_ms"),
                }
                # FlashHead internals: prefer new engine profile arrays (fast path has no [generate] prints)
                n = len(prod.get("slice_ms") or [])
                emb = prod.get("slice_embedding_ms") or []
                totals = prod.get("slice_ms") or []
                if prod.get("slice_dit_ms"):
                    dit = prod.get("slice_dit_ms") or []
                    vd = prod.get("slice_vae_ms") or []
                    color = prod.get("slice_color_ms") or []
                    motion = prod.get("slice_motion_ms") or []
                    convert = prod.get("slice_convert_ms") or []
                    post = [round(color[i] + motion[i], 1) for i in range(min(len(color), len(motion)))]
                    other = convert
                    turn["flashhead_internals"] = {
                        "source": "engine_profile",
                        "blocks": len(dit),
                        "dit_ms": summary(dit),
                        "vae_decode_ms": summary(vd),
                        "post_color_motion_ms": summary(post),
                        "color_ms": summary(color),
                        "motion_encode_ms": summary(motion),
                        "embedding_ms": summary(emb),
                        "other_pipeline_residual_ms": summary(other),
                        "slice_total_ms": summary(totals),
                    }
                elif blocks:
                    n = min(len(blocks), len(totals))
                    dit = [blocks[i]["dit_ms"] for i in range(n)]
                    vd = [blocks[i]["vae_decode_ms"] for i in range(n) if blocks[i].get("vae_decode_ms") is not None]
                    post = [
                        (blocks[i].get("color_ms") or 0.0) + (blocks[i].get("motion_encode_ms") or 0.0)
                        for i in range(n)
                    ]
                    emb = emb[:n]
                    other = [
                        totals[i] - (emb[i] if i < len(emb) else 0.0) - dit[i]
                        - (blocks[i].get("vae_decode_ms") or 0.0) - post[i]
                        for i in range(n)
                    ]
                    turn["flashhead_internals"] = {
                        "source": "stdout_blocks",
                        "blocks": len(blocks),
                        "dit_ms": summary(dit),
                        "vae_decode_ms": summary(vd),
                        "post_color_motion_ms": summary(post),
                        "embedding_ms": summary(emb),
                        "other_pipeline_residual_ms": summary(other),
                        "slice_total_ms": summary(totals[:n]),
                    }
                turn["sender"] = {
                    "first_tick_ms": send.get("first_tick_ms"),
                    "total_ms": send.get("total_ms"),
                    "prebuffer_wait_ms": send.get("prebuffer_wait_ms"),
                    "underruns": send.get("underruns"),
                    "late_resyncs": send.get("late_resyncs"),
                    "underrun_waits": send.get("underrun_waits"),
                    "slice_wait_total_ms": send.get("slice_wait_total_ms"),
                    "late_wake_max_ms": send.get("late_wake_max_ms"),
                    "tick_interval": send.get("tick_interval"),
                    "tick_jitter_ms": send.get("tick_jitter_ms"),
                    "tick_fast_lt30": send.get("tick_fast_lt30"),
                    "tick_normal_30_50": send.get("tick_normal_30_50"),
                    "tick_late_gt50": send.get("tick_late_gt50"),
                    "send_ms": send.get("send_ms"),
                }
                turn["vad"] = blog.get("vad_trigger")
                result["turns"].append(turn)
                print(
                    f"turn{ti}: reply={turn['reply_id']} len={turn['length_audio_s']}s frames={turn['length_frames']} "
                    f"first_audio={turn['first_audio_after_reply_start_ms']}ms total={turn['turn_total_after_reply_start_ms']}ms "
                    f"ts_bad={turn['audio_ts_step_bad']} gap_p95={turn['audio_arrival_gap'].get('p95')} "
                    f"gap_max={turn['audio_arrival_gap'].get('max')} slices={(prod.get('slices'))}",
                    flush=True,
                )
            await ws.close()
        try:
            client.delete(f"/v1/sessions/{wid}")
        except Exception:
            pass
        result["ok"] = all(
            t.get("reply_id") and t.get("done_ms") and not t.get("error") and t.get("audio_ts_step_bad") == 0
            for t in result["turns"]
        )
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"WROTE {args.json_out}")
        return 0 if result["ok"] else 1
    except Exception as exc:
        print(json.dumps({"exception": f"{type(exc).__name__}: {exc}", "partial": result}, ensure_ascii=False, indent=2)[:4000])
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
