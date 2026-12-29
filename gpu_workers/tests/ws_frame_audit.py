#!/usr/bin/env python3
"""M7-01 bridge WS frame audit: validate every 0x02 PCM / 0x03 JPEG frame, decode all JPEGs with PIL,
check timestamp alignment (0x02 20ms grid, 0x03 ts_audio+30ms, 2 audio : 1 video), save sample frames.

Run on the GPU host inside the flashhead env (defaults read from $HOME/data/Muse/testdata).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import struct
import sys
import time
import uuid
import wave
from pathlib import Path

import httpx
import websockets

HEADER = struct.Struct(">B3xQ")
DATA_TEST = Path.home() / "data" / "Muse" / "testdata"


def read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path} must be 16kHz mono s16le")
        return w.readframes(w.getnframes())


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
    ap.add_argument("--sample-dir", default=str(Path.home() / "data" / "Muse" / "outputs" / "m7-frames"))
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
    client = httpx.Client(base_url=base, trust_env=False, timeout=httpx.Timeout(connect=5, read=180, write=30, pool=5))
    result: dict = {}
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
            print(json.dumps({"error": "create failed", "body": r.text[:300]}, ensure_ascii=False))
            return 1
        wid = r.json()["worker_session_id"]
        user_pcm = read_wav_pcm(Path(args.user_audio))

        sample_dir = Path(args.sample_dir) if args.sample_dir else None
        if sample_dir:
            sample_dir.mkdir(parents=True, exist_ok=True)

        async with websockets.connect(f"{ws_base}/v1/sessions/{wid}/stream", max_size=4 * 1024 * 1024, ping_interval=None) as ws:
            await ws.send(json.dumps({"type": "session.start", "sample_rate": 16000}))
            ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            result["ready"] = ready
            if ready.get("type") != "session.ready":
                print(json.dumps({"error": "no session.ready", "ready": ready}, ensure_ascii=False))
                return 1
            t_session = time.monotonic()

            ts = 0
            for i in range(0, len(user_pcm), 640):
                chunk = user_pcm[i : i + 640]
                if len(chunk) < 640:
                    chunk += b"\x00" * (640 - len(chunk))
                await ws.send(HEADER.pack(0x01, ts) + chunk)
                ts += 20
            for _ in range(40):  # 800ms silence triggers VAD
                await ws.send(HEADER.pack(0x01, ts) + b"\x00" * 640)
                ts += 20

            audio_frames: list[tuple[int, int]] = []  # (ts, payload_len)
            video_frames: list[dict] = []
            video_payloads: list[bytes] = []
            text = ""
            reply_id = None
            done_ms = None
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                msg = await asyncio.wait_for(ws.recv(), timeout=150)
                if isinstance(msg, bytes):
                    ftype, fts = HEADER.unpack(msg[:12])
                    payload = msg[12:]
                    if ftype == 0x02:
                        audio_frames.append((fts, len(payload)))
                    elif ftype == 0x03:
                        now_ms = int((time.monotonic() - t_session) * 1000)
                        video_payloads.append(payload)
                        info = {"ts": fts, "bytes": len(payload), "arrive_ms": now_ms}
                        try:
                            from PIL import Image

                            img = Image.open(io.BytesIO(payload))
                            img.load()
                            info["ok"] = True
                            info["size"] = list(img.size)
                            info["mode"] = img.mode
                            info["format"] = img.format
                            import numpy as np

                            arr = np.asarray(img)
                            info["std"] = round(float(arr.std()), 2)
                            info["sha1"] = hashlib.sha1(payload).hexdigest()[:12]
                        except Exception as exc:  # noqa: BLE001
                            info["ok"] = False
                            info["error"] = f"{type(exc).__name__}: {exc}"
                        video_frames.append(info)
                else:
                    ev = json.loads(msg)
                    mtype = ev.get("type")
                    if mtype == "reply.start":
                        reply_id = ev.get("reply_id")
                    elif mtype == "reply.text_delta" and ev.get("reply_id") == reply_id:
                        text += ev.get("delta", "")
                    elif mtype == "reply.done" and ev.get("reply_id") == reply_id:
                        done_ms = ev.get("audio_duration_ms")
                        break
                    elif mtype == "error":
                        result["ws_error"] = ev
                        break
            await ws.close()

        # ---- validation ----
        n_audio = len(audio_frames)
        n_video = len(video_frames)
        problems: list[str] = []
        if n_audio == 0 or n_video == 0:
            problems.append(f"empty frames audio={n_audio} video={n_video}")
        if any(p != 640 for _, p in audio_frames):
            problems.append("0x02 payload != 640 bytes")
        if n_audio != n_video * 2:
            problems.append(f"audio/video ratio {n_audio}:{n_video} != 2:1")
        # audio timestamps: 20ms grid within each tick (ts, ts+20), next tick ts+40
        for i in range(0, len(audio_frames) - 1, 2):
            ts1 = audio_frames[i][0]
            if i + 1 < len(audio_frames) and audio_frames[i + 1][0] != ts1 + 20:
                problems.append(f"audio tick {i // 2} ts {audio_frames[i][0]},{audio_frames[i + 1][0]} not ts,ts+20")
                break
            if i + 2 < len(audio_frames) and audio_frames[i + 2][0] != ts1 + 40:
                problems.append(f"audio tick {i // 2}->{i // 2 + 1} gap {audio_frames[i + 2][0] - ts1} != 40")
                break
        base_ts = audio_frames[0][0] if audio_frames else 0
        bad_align = 0
        for idx, v in enumerate(video_frames):
            expected = base_ts + idx * 40 + 30
            if v["ts"] != expected:
                bad_align += 1
            if not v.get("ok"):
                problems.append(f"video frame {idx} decode failed: {v.get('error')}")
            elif v.get("size") != [512, 512]:
                problems.append(f"video frame {idx} size {v.get('size')}")
        if bad_align:
            problems.append(f"{bad_align} video frames not at ts_audio+30")
        if video_frames and any(v["ts"] <= video_frames[i - 1]["ts"] for i, v in enumerate(video_frames) if i > 0):
            problems.append("video timestamps not strictly increasing")
        sizes = [v["bytes"] for v in video_frames] or [0]
        unique_hashes = len({v.get("sha1") for v in video_frames})
        if n_video and unique_hashes != n_video:
            problems.append(f"video unique hashes {unique_hashes} != video frames {n_video}")
        stds = [v.get("std", 0) for v in video_frames if v.get("ok")]
        if stds and min(stds) <= 1.0:
            problems.append(f"blank video frame std min={min(stds)}")
        if done_ms is None:
            problems.append("no reply.done")
        elif n_video and done_ms != n_video * 40:
            problems.append(f"audio_duration_ms {done_ms} != video_frames*40 ({n_video * 40})")
        result.update(
            {
                "worker_session_id": wid,
                "reply_id": reply_id,
                "audio_frames": n_audio,
                "video_frames": n_video,
                "video_ok": sum(1 for v in video_frames if v.get("ok")),
                "video_sizes": {"min": min(sizes), "max": max(sizes), "avg": round(sum(sizes) / len(sizes), 1)},
                "video_unique_hashes": unique_hashes,
                "video_std_min": round(min(stds), 2) if stds else None,
                "video_std_max": round(max(stds), 2) if stds else None,
                "first_audio_ts": base_ts,
                "first_video_ts": video_frames[0]["ts"] if video_frames else None,
                "last_video_ts": video_frames[-1]["ts"] if video_frames else None,
                "alignment_bad": bad_align,
                "audio_duration_ms_evt": done_ms,
                "text_len": len(text),
                "text_preview": text[:60],
                "problems": problems,
                "ok": not problems,
            }
        )
        if sample_dir and video_payloads:
            picks = sorted({0, len(video_payloads) // 2, len(video_payloads) - 1})
            saved = []
            for idx in picks:
                fp = sample_dir / f"frame_{idx:04d}_{video_frames[idx]['ts']}ms.jpg"
                fp.write_bytes(video_payloads[idx])
                saved.append(str(fp))
            result["samples_saved"] = saved
        print(json.dumps(result, ensure_ascii=False, indent=2))
        # cleanup
        try:
            client.delete(f"/v1/sessions/{wid}")
        except Exception:
            pass
        return 0 if result["ok"] else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
