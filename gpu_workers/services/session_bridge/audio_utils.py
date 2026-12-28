"""Audio helpers for the M2 session bridge (16kHz mono s16le WAV, ffmpeg decode, resample_poly)."""
from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("ffmpeg not found in PATH and imageio_ffmpeg unavailable") from exc


def convert_to_wav16k(src: Path, dst: Path, sample_rate: int = 16000) -> Path:
    """Decode any uploaded audio/video container to mono 16kHz PCM s16le WAV."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        find_ffmpeg(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-sample_fmt",
        "s16",
        "-f",
        "wav",
        str(dst),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not dst.is_file() or dst.stat().st_size <= 44:
        raise ValueError(f"failed to decode audio ({src.name}): {proc.stderr.strip()[:300]}")
    return dst


def read_wav_s16(path: Path) -> tuple[int, np.ndarray]:
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError(f"expected 16-bit wav, got sampwidth={w.getsampwidth()}")
        channels = w.getnchannels()
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    samples = np.frombuffer(frames, dtype="<i2").astype(np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    return rate, samples


def write_wav_s16(path: Path, samples: np.ndarray, sample_rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.asarray(samples, dtype=np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(data.tobytes())


def resample_pcm16(samples: np.ndarray, src_rate: int, dst_rate: int = 16000) -> np.ndarray:
    if src_rate == dst_rate:
        return np.asarray(samples, dtype=np.int16)
    from scipy.signal import resample_poly
    from math import gcd

    g = gcd(int(src_rate), int(dst_rate))
    up = int(dst_rate) // g
    down = int(src_rate) // g
    x = np.asarray(samples, dtype=np.float32) / 32768.0
    y = resample_poly(x, up, down)
    y = np.clip(y, -1.0, 1.0)
    return (y * 32767.0).astype(np.int16)


def pad_or_trim(samples: np.ndarray, target_len: int) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.int16)
    if len(arr) >= target_len:
        return arr[:target_len]
    return np.concatenate([arr, np.zeros(target_len - len(arr), dtype=np.int16)])


def concat_wavs_same_rate(paths: list[Path]) -> tuple[int, np.ndarray]:
    if not paths:
        return 16000, np.zeros(0, dtype=np.int16)
    rate = None
    parts = []
    for p in paths:
        r, s = read_wav_s16(p)
        if rate is None:
            rate = r
        elif r != rate:
            s = resample_pcm16(s, r, rate)
        parts.append(s)
    return int(rate or 16000), np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)
