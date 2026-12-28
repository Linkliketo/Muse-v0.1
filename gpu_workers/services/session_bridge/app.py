"""FastAPI app for the M2 session bridge (127.0.0.1:18091 on node-3, tunneled to backend 18092)."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import shutil
import struct
import threading
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from .audio_utils import (
    concat_wavs_same_rate,
    convert_to_wav16k,
    pad_or_trim,
    read_wav_s16,
    resample_pcm16,
    write_wav_s16,
)
from .config import BridgeSettings
from .flashhead_engine import FlashHeadEngine, FlashHeadSettings
from .omni_client import OmniClient, OmniError

SERVICE_VERSION = "0.3.0"


def HEADER_PACK(frame_type: int, ts_ms: int) -> bytes:
    return struct.pack(">B3xQ", frame_type, int(ts_ms))
logger = logging.getLogger("muse.bridge")


class TurnCancelled(Exception):
    """Raised when an in-flight WS reply is cancelled by session.interrupt."""


@dataclass
class SessionState:
    worker_session_id: str
    session_id: str
    persona_profile_id: str
    locale: str
    portrait_path: Path
    ref_audio_path: Path
    work_dir: Path
    created_at: float


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "message": message})


def create_app(
    settings: BridgeSettings | None = None,
    engine: FlashHeadEngine | None = None,
    omni: OmniClient | None = None,
    auto_load: bool = True,
) -> FastAPI:
    cfg = settings or BridgeSettings.from_env()
    cfg.runtime_dir.mkdir(parents=True, exist_ok=True)
    cfg.resolved_omni_output_dir.mkdir(parents=True, exist_ok=True)

    fh_settings = FlashHeadSettings(
        code_dir=cfg.flashhead_code_dir,
        ckpt_dir=cfg.flashhead_ckpt_dir,
        wav2vec_dir=cfg.wav2vec_dir,
        runtime_dir=cfg.runtime_dir,
        enable_compile=cfg.flashhead_enable_compile,
        add_watermark=cfg.add_watermark,
    )
    fh_engine = engine or FlashHeadEngine(fh_settings)
    omni_client = omni or OmniClient(cfg.omni_base_url, cfg.resolved_omni_output_dir, timeout=cfg.max_turn_timeout)
    sessions: dict[str, SessionState] = {}
    session_by_backend_id: dict[str, str] = {}
    sessions_lock = threading.Lock()
    op_lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if auto_load and not fh_engine.ready:
            def _load() -> None:
                try:
                    fh_engine.load()
                    logger.info("FlashHead engine loaded and warmed up")
                except Exception:
                    logger.exception("FlashHead engine failed to load")

            threading.Thread(target=_load, name="flashhead-loader", daemon=True).start()
        yield
        omni_client.close()

    app = FastAPI(title="Muse-v0.1 Session Bridge", version=SERVICE_VERSION, lifespan=lifespan)
    app.state.settings = cfg
    app.state.engine = fh_engine
    app.state.omni = omni_client
    app.state.sessions = sessions

    async def _read_limited(upload, limit: int) -> bytes | None:
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                return None
            chunks.append(chunk)
        return b"".join(chunks)

    @app.get("/health/ready")
    async def health_ready() -> JSONResponse:
        ready = bool(fh_engine.ready)
        omni_ok = await run_in_threadpool(omni_client.health) if ready else False
        vram_used, vram_total = await run_in_threadpool(fh_engine.vram_info_mb) if ready else (0, 0)
        if ready and omni_ok:
            return JSONResponse(
                status_code=200,
                content={
                    "status": "ready",
                    "service": "session_bridge",
                    "ready": True,
                    "model": "SoulX-FlashHead-Lite",
                    "model_version": cfg.model_version,
                    "gpu_index": 1,
                    "warmup_done": True,
                    "vram_used_mb": vram_used,
                    "vram_total_mb": vram_total,
                    "omni_ready": True,
                    "warmup_ms": fh_engine.warmup_ms,
                    "service_version": SERVICE_VERSION,
                },
            )
        payload = {
            "status": "loading" if fh_engine.error is None else "error",
            "service": "session_bridge",
            "ready": False,
            "flashhead_ready": ready,
            "omni_ready": bool(omni_ok),
        }
        if fh_engine.error:
            payload["error"] = fh_engine.error
        return JSONResponse(status_code=503, content=payload)

    @app.post("/v1/sessions")
    async def create_session(request: Request) -> JSONResponse:
        if not fh_engine.ready:
            return _err(503, "MODEL_UNAVAILABLE", "session bridge is not ready yet")
        content_type = (request.headers.get("content-type") or "").lower()
        if not content_type.startswith("multipart/form-data"):
            return _err(400, "VALIDATION_ERROR", "multipart/form-data required")
        try:
            form = await request.form()
        except Exception:
            return _err(400, "VALIDATION_ERROR", "invalid multipart body")
        session_id = str(form.get("session_id") or "").strip()
        persona_profile_id = str(form.get("persona_profile_id") or "").strip()
        locale = str(form.get("locale") or "zh-CN").strip() or "zh-CN"
        interaction_mode = str(form.get("interaction_mode") or "voice_direct").strip() or "voice_direct"
        if not session_id or not persona_profile_id:
            return _err(400, "VALIDATION_ERROR", "session_id and persona_profile_id are required")
        if interaction_mode != "voice_direct":
            return _err(400, "VALIDATION_ERROR", "only interaction_mode=voice_direct is supported")
        portrait = form.get("portrait_file")
        ref_audio = form.get("ref_audio_file")
        if portrait is None or not hasattr(portrait, "read") or ref_audio is None or not hasattr(ref_audio, "read"):
            return _err(400, "VALIDATION_ERROR", "portrait_file and ref_audio_file are required")

        with sessions_lock:
            existing_wid = session_by_backend_id.get(session_id)
            if existing_wid and existing_wid in sessions:
                return JSONResponse(
                    status_code=200,
                    content={"session_id": session_id, "worker_session_id": existing_wid, "status": "ready"},
                )

        portrait_bytes = await _read_limited(portrait, cfg.max_upload_bytes)
        if portrait_bytes is None:
            return _err(413, "FILE_TOO_LARGE", f"portrait_file exceeds {cfg.max_upload_mb} MB limit")
        ref_bytes = await _read_limited(ref_audio, cfg.max_upload_bytes)
        if ref_bytes is None:
            return _err(413, "FILE_TOO_LARGE", f"ref_audio_file exceeds {cfg.max_upload_mb} MB limit")
        if not portrait_bytes or not ref_bytes:
            return _err(400, "VALIDATION_ERROR", "portrait_file and ref_audio_file must not be empty")

        if not op_lock.acquire(blocking=False):
            return _err(503, "QUEUE_BUSY", "worker is busy with another request")
        try:
            worker_id = uuid.uuid4().hex[:16]
            work_dir = cfg.runtime_dir / "sessions" / worker_id
            work_dir.mkdir(parents=True, exist_ok=True)
            portrait_path = work_dir / "portrait.png"
            portrait_path.write_bytes(portrait_bytes)
            ref_raw = work_dir / "ref_audio.raw"
            ref_raw.write_bytes(ref_bytes)
            ref_wav = work_dir / "ref_audio_16k.wav"
            try:
                await run_in_threadpool(convert_to_wav16k, ref_raw, ref_wav)
            except Exception as exc:
                return _err(400, "VALIDATION_ERROR", f"invalid ref_audio_file: {exc}")
            # Omni's APM reference-audio path fails on very long clips (>15s in testing with 65s);
            # keep the first 15s (contract recommends 3-15s reference audio).
            try:
                ref_sr, ref_pcm = await run_in_threadpool(read_wav_s16, ref_wav)
                max_ref_samples = 15 * 16000
                if ref_sr != 16000:
                    ref_pcm = resample_pcm16(ref_pcm, ref_sr, 16000)
                if len(ref_pcm) > max_ref_samples:
                    ref_pcm = ref_pcm[:max_ref_samples]
                if len(ref_pcm) == 0:
                    return _err(400, "VALIDATION_ERROR", "ref_audio_file is empty")
                await run_in_threadpool(write_wav_s16, ref_wav, ref_pcm, 16000)
            except Exception as exc:
                return _err(400, "VALIDATION_ERROR", f"invalid ref_audio_file: {exc}")

            def _prepare() -> None:
                fh_engine.prepare_session(worker_id, portrait_path)
                omni_client.init_context(ref_wav)
                omni_client.active_session_id = worker_id  # type: ignore[attr-defined]

            try:
                await run_in_threadpool(_prepare)
            except Exception as exc:
                logger.exception("session prepare failed")
                return _err(503, "MODEL_UNAVAILABLE", f"failed to prepare session: {exc}")

            state = SessionState(
                worker_session_id=worker_id,
                session_id=session_id,
                persona_profile_id=persona_profile_id,
                locale=locale,
                portrait_path=portrait_path,
                ref_audio_path=ref_wav,
                work_dir=work_dir,
                created_at=time.time(),
            )
            with sessions_lock:
                sessions[worker_id] = state
                session_by_backend_id[session_id] = worker_id
            logger.info("session created: backend=%s worker=%s persona=%s", session_id, worker_id, persona_profile_id)
            return JSONResponse(status_code=200, content={"session_id": session_id, "worker_session_id": worker_id, "status": "ready"})
        finally:
            op_lock.release()

    def _ensure_active(state: SessionState) -> None:
        if getattr(omni_client, "active_session_id", None) != state.worker_session_id or not omni_client.omni_ready:
            omni_client.init_context(state.ref_audio_path)
            omni_client.active_session_id = state.worker_session_id  # type: ignore[attr-defined]
        if fh_engine.current_session_id != state.worker_session_id:
            fh_engine.prepare_session(state.worker_session_id, state.portrait_path)

    def _generate_core(
        state: SessionState,
        user_pcm: np.ndarray,
        turn_id: str,
        work_dir: Path,
        cancel_event: threading.Event | None = None,
    ) -> dict:
        """Run one turn: user PCM -> omni reply text/audio -> FlashHead frames (without muxing)."""
        started = time.perf_counter()
        if user_pcm is None or len(user_pcm) == 0:
            raise ValueError("empty user audio")
        _ensure_active(state)
        chunk_dir = work_dir / "chunks"
        chunk_dir.mkdir(parents=True, exist_ok=True)
        chunk_len = 16000
        padded = pad_or_trim(user_pcm, ((len(user_pcm) + chunk_len - 1) // chunk_len) * chunk_len)
        chunks = [padded[i : i + chunk_len] for i in range(0, len(padded), chunk_len)]
        if not chunks:
            raise ValueError("empty user audio")
        for idx, chunk in enumerate(chunks):
            p = chunk_dir / f"chunk_{idx:03d}.wav"
            write_wav_s16(p, chunk, 16000)
            omni_client.prefill_audio(p)

        # Always finish the omni turn even if cancelled so the shared context stays consistent.
        debug_dir = work_dir / "omni_debug"
        reply_text = omni_client.decode(debug_dir)
        wavs = omni_client.wait_for_tts(timeout=180.0)
        omni_client.finish_turn()
        if cancel_event is not None and cancel_event.is_set():
            raise TurnCancelled()

        tts_rate, tts_pcm = concat_wavs_same_rate(wavs)
        reply_16k = resample_pcm16(tts_pcm, tts_rate, 16000)
        if len(reply_16k) == 0:
            raise OmniError("empty reply audio from omni")

        frames, gen_stats = fh_engine.generate_frames(state.worker_session_id, reply_16k)
        frames = fh_engine.apply_watermark(frames)
        target_samples = frames.shape[0] * 640  # 25fps -> 640 samples/frame @16k
        reply_padded = pad_or_trim(reply_16k, target_samples)
        if cancel_event is not None and cancel_event.is_set():
            raise TurnCancelled()
        latency_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "turn generated turn_id=%s frames=%d chunks=%d gen_ms=%d latency_ms=%d",
            turn_id,
            frames.shape[0],
            gen_stats["chunks"],
            gen_stats["generate_ms"],
            latency_ms,
        )
        return {
            "reply_text": reply_text,
            "frames": frames,
            "reply_padded": reply_padded,
            "gen_stats": gen_stats,
            "latency_ms": latency_ms,
        }

    def _encode_jpegs(frames: np.ndarray, quality: int = 85) -> list[bytes]:
        from PIL import Image

        out: list[bytes] = []
        for i in range(frames.shape[0]):
            buf = io.BytesIO()
            Image.fromarray(frames[i]).save(buf, format="JPEG", quality=quality)
            out.append(buf.getvalue())
        return out

    def _run_turn(state: SessionState, user_wav: Path, turn_id: str, work_dir: Path) -> dict:
        sr, user_pcm = read_wav_s16(user_wav)
        if sr != 16000:
            user_pcm = resample_pcm16(user_pcm, sr, 16000)
        core = _generate_core(state, user_pcm, turn_id, work_dir)
        frames = core["frames"]
        reply_padded = core["reply_padded"]
        out_mp4 = work_dir / "output.mp4"
        fh_engine.mux_mp4(frames, reply_padded, out_mp4, work_dir / "mux")
        out_wav = work_dir / "reply_16k.wav"
        write_wav_s16(out_wav, reply_padded, 16000)
        duration_ms = int(round(frames.shape[0] / 25.0 * 1000))
        return {
            "reply_text": core["reply_text"],
            "audio_base64": base64.b64encode(out_wav.read_bytes()).decode("ascii"),
            "audio_mime_type": "audio/wav",
            "video_base64": base64.b64encode(out_mp4.read_bytes()).decode("ascii"),
            "video_mime_type": "video/mp4",
            "duration_ms": duration_ms,
            "latency_ms": core["latency_ms"],
        }

    @app.post("/v1/sessions/{worker_session_id}/turn-mp4")
    async def turn_mp4(worker_session_id: str, request: Request) -> JSONResponse:
        if not fh_engine.ready:
            return _err(503, "MODEL_UNAVAILABLE", "session bridge is not ready yet")
        with sessions_lock:
            state = sessions.get(worker_session_id)
        if state is None:
            return _err(404, "NOT_FOUND", "worker session not found")
        content_type = (request.headers.get("content-type") or "").lower()
        if not content_type.startswith("multipart/form-data"):
            return _err(400, "VALIDATION_ERROR", "multipart/form-data required")
        try:
            form = await request.form()
        except Exception:
            return _err(400, "VALIDATION_ERROR", "invalid multipart body")
        audio = form.get("audio_file")
        if audio is None or not hasattr(audio, "read"):
            return _err(400, "VALIDATION_ERROR", "audio_file is required")
        turn_id = str(form.get("turn_id") or uuid.uuid4().hex[:12]).strip()
        audio_bytes = await _read_limited(audio, cfg.max_upload_bytes)
        if audio_bytes is None:
            return _err(413, "FILE_TOO_LARGE", f"audio_file exceeds {cfg.max_upload_mb} MB limit")
        if not audio_bytes:
            return _err(400, "VALIDATION_ERROR", "audio_file must not be empty")

        if not op_lock.acquire(blocking=False):
            return _err(503, "QUEUE_BUSY", "worker is busy with another request")
        try:
            work_dir = state.work_dir / "turns" / turn_id.replace("/", "_").replace("\\", "_")[:64]
            work_dir.mkdir(parents=True, exist_ok=True)
            raw_audio = work_dir / "user_input"
            raw_audio.write_bytes(audio_bytes)
            user_wav = work_dir / "user_16k.wav"
            try:
                await run_in_threadpool(convert_to_wav16k, raw_audio, user_wav)
            except Exception as exc:
                return _err(400, "VALIDATION_ERROR", f"invalid audio_file: {exc}")
            try:
                result = await run_in_threadpool(_run_turn, state, user_wav, turn_id, work_dir)
            except OmniError as exc:
                logger.exception("omni turn failed")
                return _err(503, "MODEL_UNAVAILABLE", str(exc))
            except ValueError as exc:
                return _err(400, "VALIDATION_ERROR", str(exc))
            except Exception as exc:
                logger.exception("turn-mp4 failed")
                return _err(500, "INTERNAL_ERROR", f"turn-mp4 failed: {type(exc).__name__}: {exc}")
            return JSONResponse(status_code=200, content=result)
        finally:
            op_lock.release()

    @app.websocket("/v1/sessions/{worker_session_id}/stream")
    async def stream_ws(ws: WebSocket, worker_session_id: str) -> None:
        await ws.accept()
        with sessions_lock:
            state = sessions.get(worker_session_id)
        if not fh_engine.ready:
            await ws.send_text(json.dumps({"type": "error", "code": "MODEL_UNAVAILABLE", "message": "session bridge is not ready yet"}))
            await ws.close(code=1011)
            return
        if state is None:
            await ws.send_text(json.dumps({"type": "error", "code": "NOT_FOUND", "message": "worker session not found"}))
            await ws.close(code=4404)
            return

        send_lock = asyncio.Lock()

        async def send_json(obj: dict) -> None:
            async with send_lock:
                await ws.send_text(json.dumps(obj, ensure_ascii=False))

        async def send_bin(frame_type: int, ts_ms: int, payload: bytes) -> None:
            async with send_lock:
                await ws.send_bytes(HEADER_PACK(frame_type, ts_ms) + payload)

        try:
            first = await asyncio.wait_for(ws.receive(), timeout=10.0)
        except asyncio.TimeoutError:
            await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": "session.start timeout"})
            await ws.close(code=4400)
            return
        except Exception:
            return
        if first.get("type") == "websocket.disconnect":
            return
        try:
            start_msg = json.loads(first.get("text") or "")
        except Exception:
            await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": "first message must be session.start JSON"})
            await ws.close(code=4400)
            return
        if start_msg.get("type") != "session.start" or int(start_msg.get("sample_rate") or 0) != 16000:
            await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": "first message must be session.start with sample_rate=16000"})
            await ws.close(code=4400)
            return

        session_start_mono = time.monotonic()
        await send_json({"type": "session.ready", "session_id": state.session_id, "worker_session_id": worker_session_id})

        stream: dict = {"reply_id": None, "thread_cancel": None, "task": None, "last_ts": 0, "reply_dirs": []}

        def trigger_turn(pcm_bytes: bytes) -> None:
            if stream["reply_id"] is not None:
                return
            reply_id = uuid.uuid4().hex[:16]
            work_dir = state.work_dir / "turns" / f"ws-{reply_id}"
            work_dir.mkdir(parents=True, exist_ok=True)
            stream["reply_dirs"].append(work_dir)
            cancel = threading.Event()
            stream["reply_id"] = reply_id
            stream["thread_cancel"] = cancel
            stream["task"] = asyncio.create_task(run_reply(pcm_bytes, work_dir, reply_id, cancel))

        async def run_reply(pcm_bytes: bytes, work_dir: Path, reply_id: str, t_cancel: threading.Event) -> None:
            if not op_lock.acquire(blocking=False):
                if stream.get("reply_id") == reply_id:
                    stream["reply_id"] = None
                    stream["thread_cancel"] = None
                await send_json({"type": "error", "code": "QUEUE_BUSY", "message": "worker is busy with another request"})
                return
            try:
                await send_json({"type": "reply.start", "reply_id": reply_id})
                user_pcm = np.frombuffer(pcm_bytes, dtype="<i2").copy()
                try:
                    core = await run_in_threadpool(_generate_core, state, user_pcm, reply_id, work_dir, t_cancel)
                except TurnCancelled:
                    return
                except Exception as exc:
                    logger.exception("ws turn failed")
                    if stream.get("reply_id") == reply_id and not t_cancel.is_set():
                        code = "MODEL_UNAVAILABLE" if isinstance(exc, OmniError) else "INTERNAL_ERROR"
                        await send_json({"type": "error", "code": code, "message": f"{type(exc).__name__}: {exc}"[:300]})
                    return
                if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                    return

                reply_text = (core["reply_text"] or "").strip()
                pieces = [reply_text[i : i + 16] for i in range(0, len(reply_text), 16)] or [""]
                for idx, piece in enumerate(pieces):
                    if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                        return
                    await send_json({"type": "reply.text_delta", "reply_id": reply_id, "delta": piece, "is_final": idx == len(pieces) - 1})

                frames = core["frames"]
                jpegs = await run_in_threadpool(_encode_jpegs, frames)
                now_ms = int((time.monotonic() - session_start_mono) * 1000)
                base_ms = max(now_ms, int(stream["last_ts"]) + 40)
                audio_bytes = core["reply_padded"].astype("<i2").tobytes()
                n_frames = int(frames.shape[0])
                for i in range(n_frames):
                    if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                        return
                    tick = time.monotonic()
                    ts_audio = base_ms + i * 40
                    # Hold send_lock for the whole 40ms tick so session.interrupt's
                    # reply.interrupted can never interleave between audio/video frames of a tick.
                    async with send_lock:
                        if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                            return
                        await ws.send_bytes(HEADER_PACK(0x02, ts_audio) + audio_bytes[i * 640 : (i + 1) * 640])
                        await ws.send_bytes(HEADER_PACK(0x02, ts_audio + 20) + audio_bytes[(i + 1) * 640 : (i + 2) * 640])
                        # video frame +30ms so the global frame sequence stays strictly increasing
                        # (audio ts, ts+20; video ts+30; next tick ts+40).
                        await ws.send_bytes(HEADER_PACK(0x03, ts_audio + 30) + jpegs[i])
                    stream["last_ts"] = ts_audio + 40
                    remain = 0.04 - (time.monotonic() - tick)
                    if remain > 0:
                        await asyncio.sleep(remain)
                if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                    return
                await send_json({"type": "reply.done", "reply_id": reply_id, "audio_duration_ms": n_frames * 40})
            except Exception:
                logger.exception("ws reply task error")
            finally:
                if stream.get("reply_id") == reply_id:
                    stream["reply_id"] = None
                    stream["thread_cancel"] = None
                    stream["task"] = None
                op_lock.release()

        FRAME_BYTES = 640
        RMS_THRESHOLD = 350.0
        SILENCE_END_MS = 700
        pending = bytearray()
        preroll: deque[bytes] = deque(maxlen=15)
        collected = bytearray()
        in_speech = False
        silence_ms = 0
        speech_ms = 0

        def reset_vad() -> None:
            nonlocal in_speech, silence_ms, speech_ms
            pending.clear()
            preroll.clear()
            collected.clear()
            in_speech = False
            silence_ms = 0
            speech_ms = 0

        def finish_turn() -> None:
            pcm = bytes(collected)
            reset_vad()
            if len(pcm) >= FRAME_BYTES:
                trigger_turn(pcm)

        def process_pcm(payload: bytes) -> None:
            nonlocal in_speech, silence_ms, speech_ms
            if stream["reply_id"] is not None:
                return  # ignore microphone audio while a reply is active
            pending.extend(payload)
            while len(pending) >= FRAME_BYTES:
                chunk = bytes(pending[:FRAME_BYTES])
                del pending[:FRAME_BYTES]
                arr = np.frombuffer(chunk, dtype="<i2").astype(np.float32)
                rms = float(np.sqrt(np.mean(arr * arr))) if len(arr) else 0.0
                if not in_speech:
                    preroll.append(chunk)
                    if rms >= RMS_THRESHOLD:
                        in_speech = True
                        speech_ms = 20
                        silence_ms = 0
                        collected.clear()
                        for p in preroll:
                            collected.extend(p)
                        preroll.clear()
                else:
                    collected.extend(chunk)
                    if rms >= RMS_THRESHOLD:
                        speech_ms += 20
                        silence_ms = 0
                    else:
                        silence_ms += 20
                        if silence_ms >= SILENCE_END_MS:
                            finish_turn()
                            break

        async def handle_text(raw: str) -> None:
            try:
                msg = json.loads(raw)
            except Exception:
                await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": "invalid JSON"})
                return
            mtype = msg.get("type")
            if mtype == "session.interrupt":
                rid = stream.get("reply_id")
                if rid is not None:
                    cancel = stream.get("thread_cancel")
                    if cancel is not None:
                        cancel.set()
                    stream["reply_id"] = None
                    await send_json({"type": "reply.interrupted", "reply_id": rid})
            elif mtype == "session.ping":
                pong: dict = {"type": "session.pong"}
                if "client_time_ms" in msg:
                    pong["client_time_ms"] = msg.get("client_time_ms")
                await send_json(pong)
            elif mtype == "turn.end":
                if stream.get("reply_id") is None and in_speech and len(collected) >= FRAME_BYTES:
                    finish_turn()
            elif mtype == "session.start":
                await send_json({"type": "session.ready", "session_id": state.session_id, "worker_session_id": worker_session_id})
            else:
                await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": f"unknown message type: {mtype}"})

        try:
            while True:
                message = await ws.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                text = message.get("text")
                data = message.get("bytes")
                if text is not None:
                    await handle_text(text)
                    continue
                if data is None:
                    continue
                if len(data) < 12 or data[1:4] != b"\x00\x00\x00":
                    await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": "invalid binary frame header"})
                    continue
                if data[0] == 0x01:
                    payload = data[12:]
                    if len(payload) > 65536:
                        await send_json({"type": "error", "code": "VALIDATION_ERROR", "message": "PCM frame exceeds 64 KiB"})
                        continue
                    process_pcm(payload)
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.exception("ws receive loop error")
        finally:
            cancel = stream.get("thread_cancel")
            if cancel is not None:
                cancel.set()
            stream["reply_id"] = None
            task = stream.get("task")
            if task is not None and not task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=3.0)
                except Exception:
                    pass
            for d in stream.get("reply_dirs", []):
                shutil.rmtree(d, ignore_errors=True)
            try:
                await ws.close()
            except Exception:
                pass

    @app.delete("/v1/sessions/{worker_session_id}")
    async def delete_session(worker_session_id: str) -> JSONResponse:
        with sessions_lock:
            state = sessions.pop(worker_session_id, None)
            if state is not None:
                session_by_backend_id.pop(state.session_id, None)
        if state is None:
            return _err(404, "NOT_FOUND", "worker session not found")
        if fh_engine.current_session_id == worker_session_id:
            fh_engine.current_session_id = None
        return JSONResponse(status_code=200, content={"closed": True, "worker_session_id": worker_session_id})

    return app
