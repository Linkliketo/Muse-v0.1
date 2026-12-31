"""FastAPI app for the M2 session bridge (127.0.0.1:18091 on node-3, tunneled to backend 18092)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import multiprocessing
import queue
import shutil
import struct
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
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
from .slice_encoder import encode_slice
from .wav_stream import WavStreamReader

SERVICE_VERSION = "0.4.0"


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
    portrait_key: str = ""
    persona_key: str = ""
    omni_ready_event: threading.Event | None = None
    omni_error: str | None = None


def _log_profile(stage: str, **data) -> None:
    try:
        payload = {"stage": stage, **data}
        logger.info("m8.profile " + json.dumps(payload, ensure_ascii=False, default=str))
    except Exception:
        logger.info("m8.profile stage=%s", stage)


def _summarize_ms(values: list[float]) -> dict:
    if not values:
        return {"count": 0}
    s = sorted(values)
    n = len(s)

    def pct(q: float) -> float:
        idx = min(n - 1, max(0, int(round((n - 1) * q))))
        return round(s[idx], 1)

    return {
        "count": n,
        "min_ms": round(s[0], 1),
        "p50_ms": pct(0.5),
        "p95_ms": pct(0.95),
        "max_ms": round(s[-1], 1),
        "mean_ms": round(sum(s) / n, 1),
    }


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
        sampling_steps=cfg.flashhead_sampling_steps,
        embed_bf16=cfg.flashhead_embed_bf16,
        fast_path=cfg.flashhead_fast_path,
        cudnn_benchmark=cfg.flashhead_cudnn_benchmark,
    )
    fh_engine = engine or FlashHeadEngine(fh_settings)
    omni_client = omni or OmniClient(cfg.omni_base_url, cfg.resolved_omni_output_dir, timeout=cfg.max_turn_timeout)
    sessions: dict[str, SessionState] = {}
    session_by_backend_id: dict[str, str] = {}
    sessions_lock = threading.Lock()
    op_lock = threading.Lock()
    omni_lock = threading.Lock()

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
        try:
            jpeg_pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            encode_pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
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

        t_create = time.perf_counter()
        ref_convert_ms = 0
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
            t_ref = time.perf_counter()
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
            ref_convert_ms = int((time.perf_counter() - t_ref) * 1000)
            portrait_key = f"{persona_profile_id}:{hashlib.sha256(portrait_bytes).hexdigest()[:12]}"
            persona_key = f"{persona_profile_id}:{hashlib.sha256(ref_pcm.astype('<i2').tobytes()).hexdigest()[:12]}"

            t_fh = time.perf_counter()
            try:
                await run_in_threadpool(fh_engine.prepare_session, worker_id, portrait_path, portrait_key)
            except Exception as exc:
                logger.exception("session FlashHead prepare failed")
                return _err(503, "MODEL_UNAVAILABLE", f"failed to prepare session: {exc}")
            fh_prepare_ms = int((time.perf_counter() - t_fh) * 1000)

            ready_event = threading.Event()
            state = SessionState(
                worker_session_id=worker_id,
                session_id=session_id,
                persona_profile_id=persona_profile_id,
                locale=locale,
                portrait_path=portrait_path,
                ref_audio_path=ref_wav,
                work_dir=work_dir,
                created_at=time.time(),
                portrait_key=portrait_key,
                persona_key=persona_key,
                omni_ready_event=ready_event,
            )
            with sessions_lock:
                sessions[worker_id] = state
                session_by_backend_id[session_id] = worker_id

            def _omni_prepare_bg() -> None:
                # Serialize omni context switches with active turns/other inits, but do NOT
                # hold op_lock, so new session creations stay fast.
                t_bg = time.perf_counter()
                omni_lock.acquire()
                reused = False
                try:
                    if omni_client.omni_ready and getattr(omni_client, "active_context_key", None) == persona_key:
                        reused = True
                        omni_client.active_session_id = worker_id  # type: ignore[attr-defined]
                    else:
                        omni_client.init_context(ref_wav)
                        omni_client.active_session_id = worker_id  # type: ignore[attr-defined]
                        omni_client.active_context_key = persona_key
                    state.omni_error = None
                    _log_profile("omni_init_bg", worker_session_id=worker_id, persona_key=persona_key,
                                 reused_context=reused, omni_init_ms=int((time.perf_counter() - t_bg) * 1000))
                except Exception as exc:
                    state.omni_error = f"{type(exc).__name__}: {exc}"
                    logger.exception("background omni init failed for worker=%s", worker_id)
                finally:
                    omni_lock.release()
                    ready_event.set()

            threading.Thread(target=_omni_prepare_bg, name=f"omni-init-{worker_id[:6]}", daemon=True).start()
            logger.info("session created: backend=%s worker=%s persona=%s", session_id, worker_id, persona_profile_id)
            _log_profile("create", worker_session_id=worker_id, create_ms=int((time.perf_counter() - t_create) * 1000),
                         fh_prepare_ms=fh_prepare_ms, ref_convert_ms=ref_convert_ms,
                         portrait_key=portrait_key[:24], bg_omni_started=True)
            return JSONResponse(status_code=200, content={"session_id": session_id, "worker_session_id": worker_id, "status": "ready"})
        finally:
            op_lock.release()

    def _wait_omni_ready(state: SessionState, timeout: float = 90.0) -> None:
        ev = state.omni_ready_event
        if ev is not None and not ev.wait(timeout):
            raise OmniError("omni context initialization timed out")
        if state.omni_error:
            raise OmniError(f"omni context initialization failed: {state.omni_error}")

    def _ensure_active(state: SessionState) -> None:
        if not omni_client.omni_ready or getattr(omni_client, "active_context_key", None) != state.persona_key:
            t0 = time.perf_counter()
            omni_client.init_context(state.ref_audio_path)
            omni_client.active_context_key = state.persona_key
            _log_profile("omni_reinit", worker_session_id=state.worker_session_id,
                         omni_init_ms=int((time.perf_counter() - t0) * 1000))
        omni_client.active_session_id = state.worker_session_id  # type: ignore[attr-defined]
        if fh_engine.current_session_id != state.worker_session_id:
            fh_engine.prepare_session(state.worker_session_id, state.portrait_path, state.portrait_key)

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
        chunk_dir = work_dir / "chunks"
        chunk_dir.mkdir(parents=True, exist_ok=True)
        chunk_len = 16000
        padded = pad_or_trim(user_pcm, ((len(user_pcm) + chunk_len - 1) // chunk_len) * chunk_len)
        chunks = [padded[i : i + chunk_len] for i in range(0, len(padded), chunk_len)]
        if not chunks:
            raise ValueError("empty user audio")
        omni_lock.acquire()
        try:
            _ensure_active(state)
            t0 = time.perf_counter()
            for idx, chunk in enumerate(chunks):
                p = chunk_dir / f"chunk_{idx:03d}.wav"
                write_wav_s16(p, chunk, 16000)
                omni_client.prefill_audio(p)
            prefill_ms = int((time.perf_counter() - t0) * 1000)

            # Always finish the omni turn even if cancelled so the shared context stays consistent.
            debug_dir = work_dir / "omni_debug"
            t0 = time.perf_counter()
            reply_text = omni_client.decode(debug_dir)
            decode_ms = int((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            wavs = omni_client.wait_for_tts(timeout=180.0)
            wait_tts_ms = int((time.perf_counter() - t0) * 1000)
            omni_client.finish_turn()
        finally:
            omni_lock.release()
        if cancel_event is not None and cancel_event.is_set():
            raise TurnCancelled()

        t0 = time.perf_counter()
        tts_rate, tts_pcm = concat_wavs_same_rate(wavs)
        reply_16k = resample_pcm16(tts_pcm, tts_rate, 16000)
        if len(reply_16k) == 0:
            raise OmniError("empty reply audio from omni")
        resample_ms = int((time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        frames, gen_stats = fh_engine.generate_frames(state.worker_session_id, reply_16k)
        generate_ms = int((time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter()
        frames = fh_engine.apply_watermark(frames)
        watermark_ms = int((time.perf_counter() - t0) * 1000)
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
        _log_profile("turn_batch", turn_id=turn_id, frames=int(frames.shape[0]), chunks=int(gen_stats["chunks"]),
                     prefill_ms=prefill_ms, decode_ms=decode_ms, wait_tts_ms=wait_tts_ms,
                     resample_ms=resample_ms, generate_ms=generate_ms, watermark_ms=watermark_ms,
                     slice_ms=gen_stats.get("chunk_times_ms"), total_ms=latency_ms)
        return {
            "reply_text": reply_text,
            "frames": frames,
            "reply_padded": reply_padded,
            "gen_stats": gen_stats,
            "latency_ms": latency_ms,
        }

    jpeg_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="m8-jpeg")
    try:
        from concurrent.futures import ProcessPoolExecutor

        encode_pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
        # warm worker so first real slice doesn't pay process spawn/import cost
        import numpy as _np

        def _warm_encode_worker() -> None:
            try:
                encode_pool.submit(encode_slice, _np.zeros((2, 64, 64, 3), dtype=_np.uint8), 85, False).result(timeout=60)
                logger.info("slice encoder worker warmed up")
            except Exception:
                logger.exception("slice encoder worker warmup failed; will fallback in-process")

        threading.Thread(target=_warm_encode_worker, name="m10-encode-warm", daemon=True).start()
    except Exception:
        logger.exception("failed to create encode_pool; fallback to in-process encoding")
        encode_pool = None

    def _encode_one_jpeg(frame, quality: int = 85) -> bytes:
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(frame).save(buf, format="JPEG", quality=quality)
        return buf.getvalue()

    def _encode_jpegs(frames: np.ndarray, quality: int = 85, concurrent: bool = False) -> list[bytes]:
        from PIL import Image

        if concurrent and frames.shape[0] > 1:
            return list(jpeg_pool.map(lambda fr: _encode_one_jpeg(fr, quality), [frames[i] for i in range(frames.shape[0])]))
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

        try:
            await run_in_threadpool(_wait_omni_ready, state)
        except OmniError as exc:
            return _err(503, "MODEL_UNAVAILABLE", str(exc))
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

        stream: dict = {
            "reply_id": None, "thread_cancel": None, "task": None, "last_ts": 0, "reply_dirs": [],
            "cooldown_until": 0.0, "last_done_mono": None, "cooldown_drops": 0,
        }

        def trigger_turn(pcm_bytes: bytes) -> str | None:
            if stream["reply_id"] is not None:
                return None
            reply_id = uuid.uuid4().hex[:16]
            work_dir = state.work_dir / "turns" / f"ws-{reply_id}"
            work_dir.mkdir(parents=True, exist_ok=True)
            stream["reply_dirs"].append(work_dir)
            cancel = threading.Event()
            stream["reply_id"] = reply_id
            stream["thread_cancel"] = cancel
            stream["task"] = asyncio.create_task(run_reply(pcm_bytes, work_dir, reply_id, cancel))
            return reply_id

        async def run_reply(pcm_bytes: bytes, work_dir: Path, reply_id: str, t_cancel: threading.Event) -> None:
            t_reply_start = time.perf_counter()
            if not op_lock.acquire(blocking=False):
                if stream.get("reply_id") == reply_id:
                    stream["reply_id"] = None
                    stream["thread_cancel"] = None
                await send_json({"type": "error", "code": "QUEUE_BUSY", "message": "worker is busy with another request"})
                return
            producer: threading.Thread | None = None
            try:
                # Contract: reply.start is emitted immediately on VAD turn trigger, before waiting
                # for a background omni init or any model work.
                await send_json({"type": "reply.start", "reply_id": reply_id})
                if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                    return
                try:
                    wait_deadline = time.monotonic() + 90.0
                    while state.omni_ready_event is not None and not state.omni_ready_event.is_set():
                        if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                            return
                        if state.omni_error:
                            break
                        if time.monotonic() > wait_deadline:
                            raise OmniError("omni context initialization timed out")
                        await asyncio.sleep(0.05)
                    if state.omni_error:
                        raise OmniError(f"omni context initialization failed: {state.omni_error}")
                except Exception as exc:
                    if not t_cancel.is_set() and stream.get("reply_id") == reply_id:
                        await send_json({"type": "error", "code": "MODEL_UNAVAILABLE", "message": f"{type(exc).__name__}: {exc}"[:300]})
                    return
                if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                    return
                loop = asyncio.get_running_loop()
                events: asyncio.Queue = asyncio.Queue()

                def emit(item) -> None:
                    try:
                        loop.call_soon_threadsafe(events.put_nowait, item)
                    except RuntimeError:
                        pass

                user_pcm = np.frombuffer(pcm_bytes, dtype="<i2").copy()

                def producer_main() -> None:
                    t_prod = time.perf_counter()
                    profile: dict = {"reply_id": reply_id}
                    enc_in: queue.Queue = queue.Queue()
                    enc_stats = {"frames": 0, "slices": 0, "wm_ms": [], "jpeg_ms": []}
                    encoder_thread: threading.Thread | None = None
                    decode_thread: threading.Thread | None = None
                    decode_done = threading.Event()
                    decode_err: list[BaseException] = []
                    enc_err: list[BaseException] = []
                    text_state = {"pending": ""}
                    text_lock = threading.Lock()
                    slice_gen_ms: list[float] = []
                    slice_embedding_ms: list[float] = []
                    slice_pipeline_ms: list[float] = []
                    slice_dit_ms: list[float] = []
                    slice_vae_ms: list[float] = []
                    slice_color_ms: list[float] = []
                    slice_motion_ms: list[float] = []
                    slice_convert_ms: list[float] = []
                    token_times_ms: list[float] = []
                    decode_meta: dict = {"start": None, "end": None}
                    first_wav_t = None
                    first_slice_t = None
                    omni_locked = False
                    try:
                        omni_lock.acquire()
                        omni_locked = True
                        _ensure_active(state)
                        slice_samples = fh_engine.start_generation(state.worker_session_id)
                        chunk_dir = work_dir / "chunks"
                        chunk_dir.mkdir(parents=True, exist_ok=True)
                        padded = pad_or_trim(user_pcm, ((len(user_pcm) + 16000 - 1) // 16000) * 16000)
                        chunks = [padded[i : i + 16000] for i in range(0, len(padded), 16000)]
                        if not chunks:
                            raise ValueError("empty user audio")
                        t0 = time.perf_counter()
                        for idx, chunk in enumerate(chunks):
                            p = chunk_dir / f"chunk_{idx:03d}.wav"
                            write_wav_s16(p, chunk, 16000)
                            omni_client.prefill_audio(p)
                        profile["prefill_ms"] = int((time.perf_counter() - t0) * 1000)

                        debug_dir = work_dir / "omni_debug"
                        omni_client._clean_turn_outputs()

                        def encode_run() -> None:
                            try:
                                while True:
                                    item = enc_in.get()
                                    if item is None:
                                        break
                                    audio_b, frames = item
                                    if t_cancel.is_set():
                                        continue
                                    t0 = time.perf_counter()
                                    if encode_pool is not None:
                                        try:
                                            jpegs, wm_ms, je_ms = encode_pool.submit(
                                                encode_slice, frames, 85, cfg.add_watermark
                                            ).result(timeout=20.0)
                                        except Exception:
                                            logger.exception("encode_pool failed; fallback in-process")
                                            wm = fh_engine.apply_watermark(frames)
                                            wm_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                                            t1 = time.perf_counter()
                                            jpegs = _encode_jpegs(wm, quality=85, concurrent=False)
                                            je_ms = round((time.perf_counter() - t1) * 1000.0, 1)
                                    else:
                                        wm = fh_engine.apply_watermark(frames)
                                        wm_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                                        t1 = time.perf_counter()
                                        jpegs = _encode_jpegs(wm, quality=85, concurrent=False)
                                        je_ms = round((time.perf_counter() - t1) * 1000.0, 1)
                                    nf = int(frames.shape[0])
                                    enc_stats["wm_ms"].append(round(wm_ms, 1))
                                    enc_stats["jpeg_ms"].append(round(je_ms, 1))
                                    enc_stats["frames"] += nf
                                    enc_stats["slices"] += 1
                                    if not t_cancel.is_set():
                                        emit(("slice", audio_b, jpegs, nf))
                            except BaseException as exc:  # noqa: BLE001
                                enc_err.append(exc)
                                logger.exception("ws encoder thread failed")

                        encoder_thread = threading.Thread(target=encode_run, name=f"ws-encode-{reply_id[:6]}", daemon=True)
                        encoder_thread.start()

                        def on_text(chunk: str) -> None:
                            token_times_ms.append(round((time.perf_counter() - t_prod) * 1000.0, 1))
                            with text_lock:
                                prev = text_state["pending"]
                                text_state["pending"] = chunk
                            if prev:
                                emit(("text", prev, False))

                        def decode_run() -> None:
                            decode_meta["start"] = time.perf_counter()
                            try:
                                omni_client.decode_stream(debug_dir, on_text)
                            except BaseException as exc:  # noqa: BLE001
                                decode_err.append(exc)
                            finally:
                                decode_meta["end"] = time.perf_counter()
                                with text_lock:
                                    pending = text_state["pending"]
                                if pending:
                                    emit(("text", pending, True))
                                else:
                                    emit(("text", "", True))
                                decode_done.set()

                        decode_thread = threading.Thread(target=decode_run, name=f"ws-decode-{reply_id[:6]}", daemon=True)
                        decode_thread.start()

                        reader = WavStreamReader(output_dir=omni_client.output_dir)
                        audio_buf = np.zeros(0, dtype=np.int16)
                        flag_seen = False
                        deadline = time.time() + 180.0
                        wav_arrivals_ms: list[float] = []

                        def consume_wavs(paths: list[Path]) -> None:
                            nonlocal audio_buf, first_wav_t, first_slice_t
                            for p in paths:
                                try:
                                    wav_rate, wav_pcm = read_wav_s16(p)
                                except Exception:
                                    continue
                                wav_arrivals_ms.append(round((time.perf_counter() - t_prod) * 1000.0, 1))
                                if wav_rate != 16000:
                                    wav_pcm = resample_pcm16(wav_pcm, wav_rate, 16000)
                                if first_wav_t is None:
                                    first_wav_t = time.perf_counter()
                                    profile["first_wav_ms"] = int((first_wav_t - t_prod) * 1000)
                                audio_buf = np.concatenate([audio_buf, wav_pcm])
                                while len(audio_buf) >= slice_samples:
                                    if t_cancel.is_set() or enc_err:
                                        break
                                    slice_audio = audio_buf[:slice_samples].copy()
                                    audio_buf = audio_buf[slice_samples:]
                                    t0 = time.perf_counter()
                                    frames, _st = fh_engine.generate_slice(slice_audio)
                                    gen_ms = (time.perf_counter() - t0) * 1000.0
                                    slice_gen_ms.append(round(gen_ms, 1))
                                    slice_embedding_ms.append(_st.get("embedding_ms", 0.0))
                                    slice_pipeline_ms.append(_st.get("pipeline_ms", 0.0))
                                    slice_dit_ms.append(_st.get("dit_ms", 0.0))
                                    slice_vae_ms.append(_st.get("vae_decode_ms", 0.0))
                                    slice_color_ms.append(_st.get("color_ms", 0.0))
                                    slice_motion_ms.append(_st.get("motion_encode_ms", 0.0))
                                    slice_convert_ms.append(_st.get("convert_ms", 0.0))
                                    if first_slice_t is None:
                                        first_slice_t = time.perf_counter()
                                        profile["first_slice_gen_done_ms"] = int((first_slice_t - t_prod) * 1000)
                                    enc_in.put((slice_audio.astype("<i2").tobytes(), frames))

                        while time.time() < deadline:
                            if enc_err:
                                raise enc_err[0]
                            if t_cancel.is_set():
                                if decode_done.is_set() and list(omni_client.output_dir.glob("round_*/tts_wav/generation_done.flag")):
                                    flag_seen = True
                                    break
                                if decode_err:
                                    break
                                time.sleep(0.03)
                                continue
                            ready_paths = reader.poll()
                            if ready_paths:
                                consume_wavs(ready_paths)
                                continue
                            flags = list(omni_client.output_dir.glob("round_*/tts_wav/generation_done.flag"))
                            if flags:
                                flag_seen = True
                            if decode_done.is_set() and flag_seen:
                                # one final poll in case the flag appeared with the last wav
                                more = reader.poll()
                                if more:
                                    consume_wavs(more)
                                    continue
                                break
                            if decode_err and not flag_seen:
                                break
                            time.sleep(0.015)

                        if decode_err and not flag_seen:
                            raise decode_err[0]
                        if t_cancel.is_set():
                            decode_done.wait(timeout=5.0)
                            t_wait = time.time()
                            while time.time() - t_wait < 5.0 and not list(omni_client.output_dir.glob("round_*/tts_wav/generation_done.flag")):
                                time.sleep(0.05)
                            try:
                                omni_client.finish_turn()
                            except Exception:
                                pass
                            if omni_locked:
                                omni_lock.release()
                                omni_locked = False
                            profile["cancelled"] = True
                        else:
                            if not reader.seen:
                                raise OmniError("no TTS wav files produced")
                            if not flag_seen:
                                raise OmniError("timed out waiting for TTS output")
                            if len(audio_buf) > 0:
                                slice_audio = pad_or_trim(audio_buf, slice_samples)
                                t0 = time.perf_counter()
                                frames, _st = fh_engine.generate_slice(slice_audio)
                                slice_gen_ms.append(round((time.perf_counter() - t0) * 1000.0, 1))
                                slice_embedding_ms.append(_st.get("embedding_ms", 0.0))
                                slice_pipeline_ms.append(_st.get("pipeline_ms", 0.0))
                                slice_dit_ms.append(_st.get("dit_ms", 0.0))
                                slice_vae_ms.append(_st.get("vae_decode_ms", 0.0))
                                slice_color_ms.append(_st.get("color_ms", 0.0))
                                slice_motion_ms.append(_st.get("motion_encode_ms", 0.0))
                                slice_convert_ms.append(_st.get("convert_ms", 0.0))
                                enc_in.put((slice_audio.astype("<i2").tobytes(), frames))
                            omni_client.finish_turn()
                            if omni_locked:
                                omni_lock.release()
                                omni_locked = False
                            profile["done_ms"] = int((time.perf_counter() - t_prod) * 1000)
                        enc_in.put(None)
                        if encoder_thread is not None:
                            encoder_thread.join(timeout=5.0)
                        if enc_err:
                            raise enc_err[0]
                        if decode_thread is not None and not t_cancel.is_set():
                            decode_thread.join(timeout=5.0)
                        profile.update({
                            "prefill_ms": profile.get("prefill_ms"),
                            "first_wav_ms": profile.get("first_wav_ms"),
                            "first_slice_gen_done_ms": profile.get("first_slice_gen_done_ms"),
                            "slices": enc_stats["slices"],
                            "frames": enc_stats["frames"],
                            "slice_ms": slice_gen_ms,
                            "slice_ms_summary": _summarize_ms(slice_gen_ms),
                            "slice_embedding_ms": slice_embedding_ms,
                            "slice_embedding_summary": _summarize_ms(slice_embedding_ms),
                            "slice_pipeline_ms": slice_pipeline_ms,
                            "slice_pipeline_summary": _summarize_ms(slice_pipeline_ms),
                            "slice_dit_ms": slice_dit_ms,
                            "slice_dit_summary": _summarize_ms(slice_dit_ms),
                            "slice_vae_ms": slice_vae_ms,
                            "slice_vae_summary": _summarize_ms(slice_vae_ms),
                            "slice_color_ms": slice_color_ms,
                            "slice_motion_ms": slice_motion_ms,
                            "slice_convert_ms": slice_convert_ms,
                            "decode_start_ms": (round((decode_meta["start"] - t_prod) * 1000.0, 1) if decode_meta.get("start") else None),
                            "decode_end_ms": (round((decode_meta["end"] - t_prod) * 1000.0, 1) if decode_meta.get("end") else None),
                            "decode_total_ms": (round((decode_meta["end"] - decode_meta["start"]) * 1000.0, 1) if decode_meta.get("start") and decode_meta.get("end") else None),
                            "decode_first_token_ms": (token_times_ms[0] if token_times_ms else None),
                            "text_token_count": len(token_times_ms),
                            "text_token_times_ms": token_times_ms,
                            "text_token_intervals_ms": [round(token_times_ms[i] - token_times_ms[i - 1], 1) for i in range(1, len(token_times_ms))],
                            "tts_wav_arrivals_ms": wav_arrivals_ms,
                            "tts_wav_intervals_ms": [round(wav_arrivals_ms[i] - wav_arrivals_ms[i - 1], 1) for i in range(1, len(wav_arrivals_ms))],
                            "watermark_ms": enc_stats["wm_ms"],
                            "jpeg_ms": enc_stats["jpeg_ms"],
                            "enc_total_ms": int((time.perf_counter() - t_prod) * 1000),
                        })
                        _log_profile("ws_turn_producer", **profile)
                        if not t_cancel.is_set():
                            emit(("done", enc_stats["frames"]))
                    except BaseException as exc:  # noqa: BLE001
                        logger.exception("ws streaming producer failed")
                        if decode_thread is not None and decode_thread.is_alive():
                            decode_thread.join(timeout=10.0)
                        if omni_locked:
                            try:
                                omni_lock.release()
                            except RuntimeError:
                                pass
                            omni_locked = False
                        try:
                            enc_in.put(None)
                        except Exception:
                            pass
                        if encoder_thread is not None:
                            encoder_thread.join(timeout=5.0)
                        if not t_cancel.is_set():
                            code = "MODEL_UNAVAILABLE" if isinstance(exc, OmniError) else "INTERNAL_ERROR"
                            emit(("error", code, f"{type(exc).__name__}: {exc}"[:300]))

                producer = threading.Thread(target=producer_main, name=f"ws-producer-{reply_id[:6]}", daemon=True)
                producer.start()

                pending_slices: deque = deque()
                sender_started = False
                queued_done = False
                total_frames = 0
                ts_next: int | None = None
                wall_next: float | None = None
                late_resyncs = 0
                late_wake_max_ms = 0.0
                send_ms_list: list[float] = []
                underrun_waits = 0
                slice_wait_total_ms = 0.0
                tick_intervals: list[float] = []
                prev_tick: float | None = None
                first_tick_ms: int | None = None
                first_slice_event_mono: float | None = None
                prebuffer_wait_ms = 0.0
                slices_sent = 0
                got_done = False
                had_error = False

                async def ingest(item) -> None:
                    nonlocal queued_done, had_error, first_slice_event_mono
                    kind = item[0]
                    if kind == "text":
                        _, delta, is_final = item
                        await send_json({"type": "reply.text_delta", "reply_id": reply_id, "delta": delta, "is_final": is_final})
                    elif kind == "slice":
                        if first_slice_event_mono is None:
                            first_slice_event_mono = time.monotonic()
                        pending_slices.append(item)
                    elif kind == "done":
                        queued_done = True
                    elif kind == "error":
                        _, code, msg = item
                        had_error = True
                        queued_done = True
                        if not t_cancel.is_set() and stream.get("reply_id") == reply_id:
                            await send_json({"type": "error", "code": code, "message": msg})

                while True:
                    need_wait = (not pending_slices and not queued_done) or (
                        (not sender_started) and len(pending_slices) < 2 and not queued_done
                    )
                    if need_wait:
                        t_wait0 = time.monotonic()
                        try:
                            item = await asyncio.wait_for(events.get(), timeout=0.2)
                        except asyncio.TimeoutError:
                            if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                                break
                            continue
                        wait_ms = (time.monotonic() - t_wait0) * 1000.0
                        if sender_started and not pending_slices:
                            slice_wait_total_ms += wait_ms
                            if wait_ms > 30.0:
                                underrun_waits += 1
                        await ingest(item)
                    while True:
                        try:
                            item = events.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        await ingest(item)
                    if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                        break
                    if had_error:
                        break
                    if (not sender_started) and (len(pending_slices) >= 2 or queued_done):
                        if pending_slices or queued_done:
                            sender_started = True
                            if first_slice_event_mono is not None:
                                prebuffer_wait_ms = round((time.monotonic() - first_slice_event_mono) * 1000.0, 1)
                    if not sender_started:
                        continue
                    if pending_slices:
                        _, audio_bytes_slice, jpegs, nf = pending_slices.popleft()
                        if ts_next is None:
                            now_mono = time.monotonic()
                            now_ms = int((now_mono - session_start_mono) * 1000)
                            ts_next = max(now_ms, int(stream.get("last_ts", 0)) + 40)
                            wall_next = now_mono
                            first_tick_ms = now_ms
                        for j in range(nf):
                            if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                                break
                            tick = time.monotonic()
                            if prev_tick is not None:
                                tick_intervals.append(round((tick - prev_tick) * 1000.0, 1))
                            prev_tick = tick
                            if wall_next is not None:
                                late_ms = (tick - wall_next) * 1000.0
                                if late_ms > 0:
                                    late_wake_max_ms = max(late_wake_max_ms, late_ms)
                                if late_ms > 25.0:
                                    # Metric only: NEVER shift the media timestamp. Audio timestamps
                                    # stay continuous (+20ms per 0x02, +40ms per tick); the fixed
                                    # wall_next schedule catches up on subsequent ticks.
                                    late_resyncs += 1
                            ts_audio = int(ts_next)
                            off = j * 1280
                            a1 = audio_bytes_slice[off : off + 640]
                            a2 = audio_bytes_slice[off + 640 : off + 1280]
                            t_send0 = time.perf_counter()
                            async with send_lock:
                                if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                                    break
                                await ws.send_bytes(HEADER_PACK(0x02, ts_audio) + a1)
                                await ws.send_bytes(HEADER_PACK(0x02, ts_audio + 20) + a2)
                                await ws.send_bytes(HEADER_PACK(0x03, ts_audio + 30) + jpegs[j])
                            send_ms_list.append(round((time.perf_counter() - t_send0) * 1000.0, 2))
                            stream["last_ts"] = ts_audio + 40
                            ts_next = int(ts_next) + 40
                            wall_next = (wall_next if wall_next is not None else tick) + 0.04
                            total_frames += 1
                            remain = wall_next - time.monotonic()
                            if remain > 0:
                                await asyncio.sleep(remain)
                        slices_sent += 1
                        continue
                    if queued_done:
                        got_done = True
                        break
                if t_cancel.is_set() or stream.get("reply_id") != reply_id:
                    return
                if got_done and not had_error:
                    await send_json({"type": "reply.done", "reply_id": reply_id, "audio_duration_ms": total_frames * 40})
                    stream["last_done_mono"] = time.monotonic()
                    stream["cooldown_until"] = stream["last_done_mono"] + COOLDOWN_S
                    try:
                        reset_vad()
                    except Exception:
                        pass
                    tick_summary = _summarize_ms(tick_intervals)
                    jitter_summary = _summarize_ms([abs(x - 40.0) for x in tick_intervals])
                    _log_profile(
                        "ws_turn_sender",
                        reply_id=reply_id,
                        first_tick_ms=first_tick_ms,
                        total_ms=int((time.perf_counter() - t_reply_start) * 1000),
                        frames=total_frames,
                        slices=slices_sent,
                        underruns=late_resyncs,
                        late_resyncs=late_resyncs,
                        underrun_waits=underrun_waits,
                        slice_wait_total_ms=round(slice_wait_total_ms, 1),
                        prebuffer_wait_ms=prebuffer_wait_ms,
                        tick_count=len(tick_intervals),
                        tick_interval=tick_summary,
                        tick_jitter_ms=jitter_summary,
                        tick_fast_lt30=sum(1 for x in tick_intervals if x < 30.0),
                        tick_normal_30_50=sum(1 for x in tick_intervals if 30.0 <= x <= 50.0),
                        tick_late_gt50=sum(1 for x in tick_intervals if x > 50.0),
                        late_wake_max_ms=round(late_wake_max_ms, 1),
                        send_ms=_summarize_ms(send_ms_list),
                    )
                elif got_done and had_error:
                    stream["last_done_mono"] = time.monotonic()
                    stream["cooldown_until"] = stream["last_done_mono"] + COOLDOWN_S
                    try:
                        reset_vad()
                    except Exception:
                        pass
            except Exception:
                logger.exception("ws reply task error")
            finally:
                if producer is not None and producer.is_alive():
                    t_cancel.set()
                    deadline = time.monotonic() + 30.0
                    while producer.is_alive() and time.monotonic() < deadline:
                        await asyncio.to_thread(producer.join, 0.5)
                    if producer.is_alive():
                        logger.error("ws producer still alive after 30s; releasing lock (reply_id=%s)", reply_id)
                if stream.get("reply_id") == reply_id:
                    stream["reply_id"] = None
                    stream["thread_cancel"] = None
                if stream.get("task") is asyncio.current_task():
                    stream["task"] = None
                op_lock.release()

        FRAME_BYTES = 640
        RMS_THRESHOLD = 350.0
        SILENCE_END_MS = 700
        MIN_SPEECH_MS = 160
        COOLDOWN_S = 0.5
        pending = bytearray()
        preroll: deque[bytes] = deque(maxlen=15)
        collected = bytearray()
        in_speech = False
        silence_ms = 0
        speech_ms = 0
        speech_run_ms = 0
        candidate_rms_sum = 0.0
        candidate_frames = 0
        speech_rms_sum = 0.0
        speech_frames = 0

        def reset_vad() -> None:
            nonlocal in_speech, silence_ms, speech_ms
            nonlocal speech_run_ms, candidate_rms_sum, candidate_frames, speech_rms_sum, speech_frames
            pending.clear()
            preroll.clear()
            collected.clear()
            in_speech = False
            silence_ms = 0
            speech_ms = 0
            speech_run_ms = 0
            candidate_rms_sum = 0.0
            candidate_frames = 0
            speech_rms_sum = 0.0
            speech_frames = 0

        def finish_turn(reason: str = "vad") -> None:
            nonlocal in_speech, silence_ms, speech_ms
            nonlocal speech_run_ms, candidate_rms_sum, candidate_frames, speech_rms_sum, speech_frames
            pcm = bytes(collected)
            now = time.monotonic()
            last_done = stream.get("last_done_mono")
            avg_rms = (speech_rms_sum / speech_frames) if speech_frames else 0.0
            trigger_speech_ms = int(speech_ms)
            trigger_frames = int(speech_frames)
            drops = int(stream.get("cooldown_drops", 0))
            stream["cooldown_drops"] = 0
            reset_vad()
            rid = trigger_turn(pcm) if len(pcm) >= FRAME_BYTES else None
            _log_profile(
                "vad_trigger",
                worker_session_id=worker_session_id,
                reply_id=rid,
                trigger_reason=reason,
                speech_ms=trigger_speech_ms,
                collected_ms=int(len(pcm) / 32),
                avg_rms=round(avg_rms, 1),
                speech_frames=trigger_frames,
                since_last_done_ms=(round((now - last_done) * 1000.0, 1) if last_done is not None else None),
                cooldown_drops=drops,
            )

        def process_pcm(payload: bytes) -> None:
            nonlocal in_speech, silence_ms, speech_ms
            nonlocal speech_run_ms, candidate_rms_sum, candidate_frames, speech_rms_sum, speech_frames
            now = time.monotonic()
            if now < float(stream.get("cooldown_until", 0.0)):
                # Post-reply cooldown: drop microphone echo/tail and reset all residual state.
                stream["cooldown_drops"] = int(stream.get("cooldown_drops", 0)) + 1
                pending.clear()
                preroll.clear()
                collected.clear()
                in_speech = False
                silence_ms = 0
                speech_ms = 0
                speech_run_ms = 0
                candidate_rms_sum = 0.0
                candidate_frames = 0
                speech_rms_sum = 0.0
                speech_frames = 0
                return
            if stream["reply_id"] is not None:
                # Ignore and clear residual frames while a reply is active.
                pending.clear()
                preroll.clear()
                collected.clear()
                in_speech = False
                silence_ms = 0
                speech_ms = 0
                speech_run_ms = 0
                candidate_rms_sum = 0.0
                candidate_frames = 0
                speech_rms_sum = 0.0
                speech_frames = 0
                return
            pending.extend(payload)
            while len(pending) >= FRAME_BYTES:
                chunk = bytes(pending[:FRAME_BYTES])
                del pending[:FRAME_BYTES]
                arr = np.frombuffer(chunk, dtype="<i2").astype(np.float32)
                rms = float(np.sqrt(np.mean(arr * arr))) if len(arr) else 0.0
                if not in_speech:
                    preroll.append(chunk)
                    if rms >= RMS_THRESHOLD:
                        speech_run_ms += 20
                        candidate_rms_sum += rms
                        candidate_frames += 1
                        if speech_run_ms >= MIN_SPEECH_MS:
                            in_speech = True
                            speech_ms = speech_run_ms
                            silence_ms = 0
                            speech_rms_sum = candidate_rms_sum
                            speech_frames = candidate_frames
                            speech_run_ms = 0
                            candidate_rms_sum = 0.0
                            candidate_frames = 0
                            collected.clear()
                            for p in preroll:
                                collected.extend(p)
                            preroll.clear()
                    else:
                        speech_run_ms = 0
                        candidate_rms_sum = 0.0
                        candidate_frames = 0
                else:
                    collected.extend(chunk)
                    if rms >= RMS_THRESHOLD:
                        speech_ms += 20
                        silence_ms = 0
                        speech_rms_sum += rms
                        speech_frames += 1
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
                    now_i = time.monotonic()
                    stream["last_done_mono"] = now_i
                    stream["cooldown_until"] = now_i + COOLDOWN_S
                    try:
                        reset_vad()
                    except Exception:
                        pass
                    await send_json({"type": "reply.interrupted", "reply_id": rid})
            elif mtype == "session.ping":
                pong: dict = {"type": "session.pong"}
                if "client_time_ms" in msg:
                    pong["client_time_ms"] = msg.get("client_time_ms")
                await send_json(pong)
            elif mtype == "turn.end":
                if stream.get("reply_id") is None and in_speech and len(collected) >= FRAME_BYTES:
                    finish_turn("turn.end")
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
            dirs = list(stream.get("reply_dirs", []))
            if task is not None and not task.done():
                try:
                    # Wait for the producer drain + op_lock release before deleting turn temp dirs;
                    # avoids rmtree racing with an in-flight producer writing into the same dir.
                    await asyncio.wait_for(asyncio.shield(task), timeout=25.0)
                except Exception:
                    logger.warning("ws task did not finish before cleanup timeout; deferring temp cleanup", exc_info=True)

                    async def _deferred_cleanup(t=task, paths=dirs):
                        try:
                            await asyncio.shield(t)
                        finally:
                            for d in paths:
                                shutil.rmtree(d, ignore_errors=True)

                    try:
                        asyncio.create_task(_deferred_cleanup())
                        dirs = []
                    except Exception:
                        pass
            for d in dirs:
                if task is None or task.done():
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
