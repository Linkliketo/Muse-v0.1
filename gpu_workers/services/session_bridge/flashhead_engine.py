"""Resident SoulX-FlashHead Lite engine (GPU 1) used by the M2 session bridge."""
from __future__ import annotations

import logging
import os
import sys
import time
import types
from collections import deque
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

    def prepare_session(self, worker_session_id: str, portrait_path: Path) -> None:
        if not self.ready or self.pipeline is None:
            raise RuntimeError("FlashHead engine is not ready")
        started = time.perf_counter()
        self._prepare_with_image(portrait_path)
        self.current_session_id = worker_session_id
        self.current_person_name = self.pipeline.person_name
        logger.info(
            "portrait latent cached for session %s in %.2fs (person_name=%s)",
            worker_session_id,
            time.perf_counter() - started,
            self.current_person_name,
        )

    # --------------------------------------------------------------- inference
    def generate_frames(self, worker_session_id: str, audio_s16_16k: np.ndarray) -> tuple[np.ndarray, dict]:
        """Generate 512x512 frames aligned at 25fps (640 samples/frame) from 16kHz s16 audio."""
        if not self.ready or self.pipeline is None or self.fhi is None:
            raise RuntimeError("FlashHead engine is not ready")
        if worker_session_id != self.current_session_id:
            raise RuntimeError("portrait cache mismatch: session was not prepared")
        import torch

        started = time.perf_counter()
        slice_samples = self.slice_len * self.sample_rate // self.fps
        audio = np.asarray(audio_s16_16k, dtype=np.float32) / 32768.0
        remainder = len(audio) % slice_samples
        if remainder:
            audio = np.concatenate([audio, np.zeros(slice_samples - remainder, dtype=np.float32)])
        if len(audio) == 0:
            audio = np.zeros(slice_samples, dtype=np.float32)
        slices = audio.reshape(-1, slice_samples)

        self.pipeline.reset_person_name(self.current_person_name)
        self.pipeline.generator.manual_seed(self.settings.seed)

        cached_len = self.sample_rate * self.cached_audio_duration
        audio_dq = deque([0.0] * cached_len, maxlen=cached_len)
        audio_end_idx = self.cached_audio_duration * self.fps
        audio_start_idx = audio_end_idx - self.frame_num

        chunks: list[np.ndarray] = []
        chunk_times_ms: list[int] = []
        for idx, chunk in enumerate(slices):
            t0 = time.perf_counter()
            audio_dq.extend(chunk.tolist())
            audio_array = np.array(audio_dq, dtype=np.float32)
            embedding = self.fhi.get_audio_embedding(self.pipeline, audio_array, audio_start_idx, audio_end_idx)
            video = self.fhi.run_pipeline(self.pipeline, embedding)
            new_frames = video[self.motion_frames_num :].cpu().numpy().astype(np.uint8)
            chunks.append(new_frames)
            chunk_times_ms.append(int((time.perf_counter() - t0) * 1000))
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
            out = frames.copy()
            text = "AI GENERATED"
            for i in range(out.shape[0]):
                img = Image.fromarray(out[i])
                draw = ImageDraw.Draw(img)
                if font is not None:
                    bbox = draw.textbbox((0, 0), text, font=font)
                    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                else:
                    tw, th = 96, 12
                x = out.shape[2] - tw - 14
                y = out.shape[1] - th - 14
                draw.rectangle([x - 6, y - 4, x + tw + 6, y + th + 4], fill=(0, 0, 0))
                draw.text((x, y), text, fill=(255, 255, 255), font=font)
                out[i] = np.asarray(img, dtype=np.uint8)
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
