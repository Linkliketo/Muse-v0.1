"""Resident SoulX-FlashHead Lite engine (GPU 1) used by the M2 session bridge."""
from __future__ import annotations

import logging
import os
import sys
import time
import types
from collections import OrderedDict, deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger("muse.bridge.flashhead")


@dataclass
class FlashHeadSettings:
    code_dir: Path
    ckpt_dir: Path
    wav2vec_dir: Path
    runtime_dir: Path
    seed: int = 42
    enable_compile: bool = False
    add_watermark: bool = True
    mock: bool = False


class FlashHeadEngine:
    def __init__(self, settings: FlashHeadSettings):
        self.settings = settings
        self.pipeline = None
        self.fhi = None
        self.infer_params: dict = {}
        self.ready = False
        self.error: str | None = None
        self.loaded_at: str | None = None
        self.warmup_ms: int | None = None
        self.current_session_id: str | None = None
        self.current_person_name: str | None = None
        self.frame_num = 33
        self.motion_frames_num = 9
        self.slice_len = 24
        self.fps = 25
        self.sample_rate = 16000
        self.cached_audio_duration = 8
        self._device = "cuda"
        self._portrait_cache: "OrderedDict[str, dict]" = OrderedDict()
        self._wm_cache: dict[tuple[int, int], tuple] = {}
        self._stream_audio_dq = None
        self._stream_audio_start_idx = 0
        self._stream_audio_end_idx = 0
        self._stream_slices = 0

    # ------------------------------------------------------------------ setup
    def _install_mediapipe_stub_if_missing(self) -> None:
        try:
            import mediapipe  # noqa: F401
        except Exception:
            logger.warning("mediapipe not importable; installing minimal stub (use_face_crop=False path only)")
            stub = types.ModuleType("mediapipe")
            stub.solutions = types.SimpleNamespace(face_detection=None)
            sys.modules["mediapipe"] = stub

    def load(self) -> None:
        if self.ready:
            return
        try:
            import torch

            if not torch.cuda.is_available():
                raise RuntimeError("torch.cuda.is_available() is False in FlashHead worker")
            self._device = "cuda"
            if not self.settings.ckpt_dir.is_dir():
                raise FileNotFoundError(f"FlashHead ckpt dir missing: {self.settings.ckpt_dir}")
            if not self.settings.wav2vec_dir.is_dir():
                raise FileNotFoundError(f"wav2vec dir missing: {self.settings.wav2vec_dir}")
            self.settings.code_dir = self.settings.code_dir.resolve()
            if str(self.settings.code_dir) not in sys.path:
                sys.path.insert(0, str(self.settings.code_dir))
            # Official inference.py opens "flash_head/configs/infer_params.yaml" relative to cwd.
            os.chdir(self.settings.code_dir)
            self._install_mediapipe_stub_if_missing()

            import flash_head.src.pipeline.flash_head_pipeline as fhp

            fhp.COMPILE_MODEL = bool(self.settings.enable_compile)
            fhp.COMPILE_VAE = bool(self.settings.enable_compile)
            fhp.USE_FP8_GEMM = False
            fhp.USE_LOSSY_ACCEL = False

            import flash_head.inference as fhi

            self.fhi = fhi
            started = time.perf_counter()
            self.pipeline = fhi.get_pipeline(
                world_size=1,
                ckpt_dir=str(self.settings.ckpt_dir),
                model_type="lite",
                wav2vec_dir=str(self.settings.wav2vec_dir),
            )
            self.infer_params = fhi.get_infer_params()
            self.frame_num = int(self.infer_params["frame_num"])
            self.motion_frames_num = int(self.infer_params["motion_frames_num"])
            self.slice_len = self.frame_num - self.motion_frames_num
            self.fps = int(self.infer_params["tgt_fps"])
            self.sample_rate = int(self.infer_params["sample_rate"])
            self.cached_audio_duration = int(self.infer_params["cached_audio_duration"])
            logger.info(
                "FlashHead pipeline loaded in %.2fs (frame_num=%d motion=%d slice=%d)",
                time.perf_counter() - started,
                self.frame_num,
                self.motion_frames_num,
                self.slice_len,
            )
            self._warmup()
            self.ready = True
            self.loaded_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.error = None
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.ready = False
            raise

    def _prepare_with_image(self, image_path: Path) -> None:
        assert self.fhi is not None and self.pipeline is not None
        ip = self.fhi.get_infer_params()
        self.fhi.get_base_data(
            self.pipeline,
            str(image_path),
            base_seed=self.settings.seed,
            use_face_crop=False,
        )
        # get_base_data reads module-level infer_params; keep local copy in sync
        self.infer_params = ip

    def _warmup(self) -> None:
        started = time.perf_counter()
        warm_dir = self.settings.runtime_dir / "warmup"
        warm_dir.mkdir(parents=True, exist_ok=True)
        img_path = warm_dir / "warmup_portrait.png"
        try:
            from PIL import Image

            arr = np.zeros((512, 512, 3), dtype=np.uint8)
            arr[:, :, 0] = 180
            arr[:, :, 1] = 140
            arr[:, :, 2] = 120
            Image.fromarray(arr).save(img_path)
        except Exception:
            pass
        if not img_path.is_file():
            raise RuntimeError("failed to create warmup portrait image")
        self._prepare_with_image(img_path)
        assert self.pipeline is not None and self.fhi is not None
        self.pipeline.reset_person_name(self.pipeline.person_name)
        self.pipeline.generator.manual_seed(self.settings.seed)
        cached_len = self.sample_rate * self.cached_audio_duration
        audio_array = np.zeros(cached_len, dtype=np.float32)
        audio_end_idx = self.cached_audio_duration * self.fps
        audio_start_idx = audio_end_idx - self.frame_num
        audio_embedding = self.fhi.get_audio_embedding(self.pipeline, audio_array, audio_start_idx, audio_end_idx)
        video = self.fhi.run_pipeline(self.pipeline, audio_embedding)
        _ = video[self.motion_frames_num :]
        self.warmup_ms = int((time.perf_counter() - started) * 1000)
        logger.info("FlashHead warmup finished in %d ms", self.warmup_ms)

    def prepare_session(self, worker_session_id: str, portrait_path: Path, cache_key: str | None = None) -> None:
        if not self.ready or self.pipeline is None:
            raise RuntimeError("FlashHead engine is not ready")
        started = time.perf_counter()
        if cache_key and cache_key in self._portrait_cache:
            self._portrait_cache.move_to_end(cache_key)
            cached = self._portrait_cache[cache_key]
            self.pipeline.cond_image_dict = dict(cached["cond_image_dict"])
            self.pipeline.cond_image_tensor_dict = dict(cached["cond_image_tensor_dict"])
            self.pipeline.ref_img_latent_dict = dict(cached["ref_img_latent_dict"])
            self.pipeline.reset_person_name(cached["person_name"])
            self.current_person_name = self.pipeline.person_name
            self.current_session_id = worker_session_id
            logger.info(
                "portrait latent cache hit for session %s in %.4fs (cache_key=%s)",
                worker_session_id,
                time.perf_counter() - started,
                cache_key[:24],
            )
            return
        self._prepare_with_image(portrait_path)
        self.current_session_id = worker_session_id
        self.current_person_name = self.pipeline.person_name
        if cache_key:
            self._portrait_cache[cache_key] = {
                "cond_image_dict": dict(self.pipeline.cond_image_dict),
                "cond_image_tensor_dict": dict(self.pipeline.cond_image_tensor_dict),
                "ref_img_latent_dict": dict(self.pipeline.ref_img_latent_dict),
                "person_name": self.pipeline.person_name,
            }
            while len(self._portrait_cache) > 16:
                self._portrait_cache.popitem(last=False)
        logger.info(
            "portrait latent cached for session %s in %.2fs (person_name=%s, cache_key=%s)",
            worker_session_id,
            time.perf_counter() - started,
            self.current_person_name,
            (cache_key or "")[:24],
        )

    # --------------------------------------------------------------- inference
    def start_generation(self, worker_session_id: str) -> int:
        """Reset stream state for a new turn; returns slice_samples (640 * slice_len)."""
        if not self.ready or self.pipeline is None or self.fhi is None:
            raise RuntimeError("FlashHead engine is not ready")
        if worker_session_id != self.current_session_id:
            raise RuntimeError("portrait cache mismatch: session was not prepared")
        self.pipeline.reset_person_name(self.current_person_name)
        self.pipeline.generator.manual_seed(self.settings.seed)
        cached_len = self.sample_rate * self.cached_audio_duration
        self._stream_audio_dq = deque([0.0] * cached_len, maxlen=cached_len)
        self._stream_audio_end_idx = self.cached_audio_duration * self.fps
        self._stream_audio_start_idx = self._stream_audio_end_idx - self.frame_num
        self._stream_slices = 0
        return self.slice_len * self.sample_rate // self.fps

    def generate_slice(self, audio_slice_s16: np.ndarray) -> tuple[np.ndarray, dict]:
        """Generate exactly one slice (slice_len frames) from slice_len*640 audio samples."""
        if not self.ready or self.pipeline is None or self.fhi is None or self._stream_audio_dq is None:
            raise RuntimeError("FlashHead streaming generation was not started")
        started = time.perf_counter()
        slice_samples = self.slice_len * self.sample_rate // self.fps
        audio = np.asarray(audio_slice_s16, dtype=np.float32) / 32768.0
        if len(audio) < slice_samples:
            audio = np.concatenate([audio, np.zeros(slice_samples - len(audio), dtype=np.float32)])
        elif len(audio) > slice_samples:
            audio = audio[:slice_samples]
        self._stream_audio_dq.extend(audio.tolist())
        audio_array = np.array(self._stream_audio_dq, dtype=np.float32)
        t_emb = time.perf_counter()
        emb = self.fhi.get_audio_embedding(
            self.pipeline, audio_array, self._stream_audio_start_idx, self._stream_audio_end_idx
        )
        embedding_ms = (time.perf_counter() - t_emb) * 1000.0
        t_pipe = time.perf_counter()
        video = self.fhi.run_pipeline(self.pipeline, emb)
        pipeline_ms = (time.perf_counter() - t_pipe) * 1000.0
        frames = video[self.motion_frames_num :].cpu().numpy().astype(np.uint8)
        self._stream_slices += 1
        return frames, {
            "slice_ms": int((time.perf_counter() - started) * 1000),
            "embedding_ms": round(embedding_ms, 1),
            "pipeline_ms": round(pipeline_ms, 1),
        }

    def generate_frames(self, worker_session_id: str, audio_s16_16k: np.ndarray) -> tuple[np.ndarray, dict]:
        """Generate 512x512 frames aligned at 25fps (640 samples/frame) from 16kHz s16 audio."""
        if not self.ready or self.pipeline is None or self.fhi is None:
            raise RuntimeError("FlashHead engine is not ready")
        if worker_session_id != self.current_session_id:
            raise RuntimeError("portrait cache mismatch: session was not prepared")
        import torch

        started = time.perf_counter()
        slice_samples = self.start_generation(worker_session_id)
        audio = np.asarray(audio_s16_16k, dtype=np.float32) / 32768.0
        remainder = len(audio) % slice_samples
        if remainder:
            audio = np.concatenate([audio, np.zeros(slice_samples - remainder, dtype=np.float32)])
        if len(audio) == 0:
            audio = np.zeros(slice_samples, dtype=np.float32)
        slices = audio.reshape(-1, slice_samples)

        chunks: list[np.ndarray] = []
        chunk_times_ms: list[int] = []
        for chunk in slices:
            new_frames, st = self.generate_slice((chunk * 32768.0).astype(np.int16))
            chunks.append(new_frames)
            chunk_times_ms.append(int(st["slice_ms"]))
        frames = np.concatenate(chunks, axis=0)
        torch.cuda.synchronize()
        stats = {
            "chunks": len(chunks),
            "frames": int(frames.shape[0]),
            "chunk_times_ms": chunk_times_ms,
            "generate_ms": int((time.perf_counter() - started) * 1000),
        }
        return frames, stats

    def apply_watermark(self, frames: np.ndarray) -> np.ndarray:
        if not self.settings.add_watermark:
            return frames
        try:
            h, w = int(frames.shape[1]), int(frames.shape[2])
            key = (h, w)
            cached = self._wm_cache.get(key)
            if cached is None:
                from PIL import Image, ImageDraw

                font_path = None
                for cand in (
                    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
                ):
                    if Path(cand).is_file():
                        font_path = cand
                        break
                font = ImageFont_load(font_path, 18) if font_path else None
                text = "AI GENERATED"
                canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                draw = ImageDraw.Draw(canvas)
                if font is not None:
                    bbox = draw.textbbox((0, 0), text, font=font)
                    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                else:
                    tw, th = 96, 12
                x = w - tw - 14
                y = h - th - 14
                draw.rectangle([x - 6, y - 4, x + tw + 6, y + th + 4], fill=(0, 0, 0, 255))
                draw.text((x, y), text, fill=(255, 255, 255, 255), font=font)
                arr = np.asarray(canvas)
                alpha = arr[..., 3]
                ys, xs = np.where(alpha > 0)
                if len(ys) == 0:
                    return frames
                y0, y1 = int(ys.min()), int(ys.max()) + 1
                x0, x1 = int(xs.min()), int(xs.max()) + 1
                rgb = arr[y0:y1, x0:x1, :3].astype(np.float32)
                a = (arr[y0:y1, x0:x1, 3:4].astype(np.float32) / 255.0)
                cached = (y0, y1, x0, x1, rgb, a)
                self._wm_cache[key] = cached
            y0, y1, x0, x1, rgb, a = cached
            out = frames.copy()
            for i in range(out.shape[0]):
                patch = out[i, y0:y1, x0:x1].astype(np.float32)
                out[i, y0:y1, x0:x1] = np.clip(patch * (1.0 - a) + rgb * a, 0, 255).astype(np.uint8)
            return out
        except Exception as exc:
            logger.warning("watermark overlay skipped: %s", exc)
            return frames

    def mux_mp4(self, frames: np.ndarray, audio_s16_16k: np.ndarray, out_mp4: Path, work_dir: Path) -> None:
        """Write 512x512@25fps H.264 + AAC MP4 with faststart."""
        import imageio.v2 as imageio

        from .audio_utils import find_ffmpeg, write_wav_s16

        work_dir.mkdir(parents=True, exist_ok=True)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        temp_video = work_dir / "video_only.mp4"
        temp_wav = work_dir / "audio_16k.wav"
        write_wav_s16(temp_wav, audio_s16_16k, 16000)
        writer = imageio.get_writer(
            str(temp_video),
            format="mp4",
            mode="I",
            fps=self.fps,
            codec="libx264",
            ffmpeg_params=["-pix_fmt", "yuv420p", "-bf", "0"],
        )
        try:
            for i in range(frames.shape[0]):
                writer.append_data(frames[i])
        finally:
            writer.close()
        cmd = [
            find_ffmpeg(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(temp_video),
            "-i",
            str(temp_wav),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        import subprocess

        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not out_mp4.is_file() or out_mp4.stat().st_size == 0:
            raise RuntimeError(f"ffmpeg mux failed: {proc.stderr.strip()[:300]}")

    def vram_info_mb(self) -> tuple[int, int]:
        try:
            import torch

            free, total = torch.cuda.mem_get_info()
            return int((total - free) / (1024 * 1024)), int(total / (1024 * 1024))
        except Exception:
            return 0, 0


def ImageFont_load(font_path: str, size: int):
    from PIL import ImageFont

    try:
        return ImageFont.truetype(font_path, size)
    except Exception:
        return ImageFont.load_default()
