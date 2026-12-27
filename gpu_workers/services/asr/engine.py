"""Resident CPU ASR engine wrapper around faster-whisper (CTranslate2 int8)."""
from __future__ import annotations

import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import AsrSettings
from .text_match import evaluate_consent


class AudioDecodeError(ValueError):
    """Raised when the uploaded audio cannot be decoded or is empty."""


class ConsentAsrEngine:
    """Loads the faster-whisper model once; serializes CPU transcription calls."""

    def __init__(self, settings: AsrSettings):
        self.settings = settings
        self._model = None
        self._lock = threading.Lock()
        self.ready = False
        self.error: str | None = None
        self.loaded_at: str | None = None
        self.faster_whisper_version: str | None = None

    def load(self) -> None:
        from faster_whisper import WhisperModel

        if self.ready and self._model is not None:
            return
        try:
            version = "unknown"
            try:
                import faster_whisper

                version = getattr(faster_whisper, "__version__", "unknown")
            except Exception:
                pass
            model_dir = Path(self.settings.model_dir)
            if not model_dir.is_dir():
                raise FileNotFoundError(f"ASR model directory not found: {model_dir}")
            self._model = WhisperModel(
                str(model_dir),
                device=self.settings.device,
                compute_type=self.settings.compute_type,
                cpu_threads=max(1, int(self.settings.cpu_threads)),
                local_files_only=True,
            )
            self.faster_whisper_version = version
            self.loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.ready = True
            self.error = None
        except Exception as exc:  # pragma: no cover - exercised via failure smoke
            self.error = f"{type(exc).__name__}: {exc}"
            self.ready = False
            raise

    def status(self) -> dict:
        return {
            "service": "consent-asr",
            "ready": bool(self.ready),
            "status": "ready" if self.ready else ("error" if self.error else "loading"),
            "asr_backend": "faster-whisper",
            "asr_model": self.settings.model_name,
            "asr_version": self.faster_whisper_version or "unloaded",
            "model_dir": str(self.settings.model_dir),
            "device": self.settings.device,
            "compute_type": self.settings.compute_type,
            "language_default": self.settings.language,
            "loaded_at": self.loaded_at,
            **({"error": self.error} if self.error else {}),
        }

    @staticmethod
    def _guess_suffix(filename: str | None, audio_bytes: bytes) -> str:
        known = {".wav", ".mp3", ".ogg", ".oga", ".webm", ".m4a", ".flac", ".mp4"}
        if filename:
            suffix = Path(filename).suffix.lower()
            if suffix in known:
                return suffix
        if audio_bytes[:4] == b"RIFF":
            return ".wav"
        if audio_bytes[:4] == b"OggS":
            return ".ogg"
        if audio_bytes[:4] == b"\x1aE\xdf\xa3":
            return ".webm"
        if audio_bytes[:3] == b"ID3" or audio_bytes[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
            return ".mp3"
        if audio_bytes[:4] == b"fLaC":
            return ".flac"
        return ".wav"

    def verify(
        self,
        audio_bytes: bytes,
        challenge_text: str,
        filename: str | None = None,
        language: str | None = None,
        threshold: float | None = None,
    ) -> dict:
        if not self.ready or self._model is None:
            raise RuntimeError("ASR model is not ready")
        if not audio_bytes:
            raise AudioDecodeError("empty audio payload")

        started = time.perf_counter()
        used_language = (language or self.settings.language or "zh").strip()
        used_threshold = float(self.settings.match_threshold if threshold is None else threshold)
        suffix = self._guess_suffix(filename, audio_bytes)

        try:
            with tempfile.TemporaryDirectory(prefix="muse_asr_") as tmp_dir:
                audio_path = Path(tmp_dir) / f"input{suffix}"
                audio_path.write_bytes(audio_bytes)
                with self._lock:
                    segments, info = self._model.transcribe(
                        str(audio_path),
                        language=None if used_language.lower() == "auto" else used_language,
                        beam_size=5,
                        vad_filter=self.settings.vad_filter,
                        initial_prompt=self.settings.initial_prompt if used_language.lower().startswith("zh") else None,
                        condition_on_previous_text=False,
                    )
                    segments = list(segments)
        except Exception as exc:
            raise AudioDecodeError(f"failed to transcribe audio: {type(exc).__name__}: {exc}") from exc

        transcript = "".join(segment.text for segment in segments).strip()
        # Per contracts/internal-model-api.md: silence/noise returns 200 with empty transcript and matched=false.

        last_end = max((float(segment.end) for segment in segments), default=0.0)
        duration_ms = int(round(max(float(getattr(info, "duration", 0.0) or 0.0), last_end) * 1000))
        latency_ms = int(round((time.perf_counter() - started) * 1000))

        evaluation = evaluate_consent(challenge_text, transcript, used_threshold)
        return {
            "transcript": transcript,
            "similarity": evaluation["similarity"],
            "matched": evaluation["matched"],
            "threshold": evaluation["threshold"],
            "digits_expected": evaluation["digits_expected"],
            "digits_found": evaluation["digits_found"],
            "model": f"faster-whisper-{self.settings.model_name}",
            "language": used_language,
            "duration_ms": duration_ms,
            "latency_ms": latency_ms,
        }
