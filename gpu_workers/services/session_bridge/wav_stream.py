"""Incremental, numerically-ordered WAV stream reader for omni TTS output.

omni's T2W thread writes wav_<n>.wav files while stream_decode is still running.
Lexicographic glob order breaks at wav_10 (wav_0, wav_1, wav_10, wav_2 ...), so
we sort by numeric suffix, pick the active round directory, and only yield
contiguous, fully-flushed WAV files.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path


def wav_index(path: Path) -> int:
    try:
        return int(path.stem.rsplit("_", 1)[-1])
    except (ValueError, IndexError):
        return -1


def wav_file_ready(path: Path) -> bool:
    """True once the canonical 44-byte PCM header declares a non-empty, flushed data chunk."""
    try:
        size = path.stat().st_size
        if size <= 44:
            return False
        with path.open("rb") as f:
            hdr = f.read(44)
        if len(hdr) != 44 or hdr[:4] != b"RIFF" or hdr[8:12] != b"WAVE":
            return False
        if hdr[12:16] != b"fmt " or hdr[36:40] != b"data":
            return False
        data_size = struct.unpack_from("<I", hdr, 40)[0]
        if data_size == 0 or data_size == 0xFFFFFFFF:
            return False
        # T2W writes 16-bit mono PCM: data payload must be even and fully present.
        if data_size % 2 != 0 or size < 44 + data_size:
            return False
        return True
    except OSError:
        return False


@dataclass
class WavStreamReader:
    """Poll new TTS wav files in numeric order, restricted to the active round dir."""

    output_dir: Path
    seen: set[Path] = field(default_factory=set)
    active_dir: Path | None = None
    expected_idx: int | None = None

    def _active_round_dir(self) -> Path | None:
        if self.active_dir is not None:
            return self.active_dir
        candidates: dict[Path, float] = {}
        for p in self.output_dir.glob("round_*/tts_wav/wav_*.wav"):
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            parent = p.parent
            if mt > candidates.get(parent, -1.0):
                candidates[parent] = mt
        if not candidates:
            return None
        self.active_dir = max(candidates, key=candidates.get)
        return self.active_dir

    def poll(self) -> list[Path]:
        """Return ready wav paths in numeric order (contiguous from expected_idx)."""
        d = self._active_round_dir()
        if d is None:
            return []
        files: dict[int, Path] = {}
        for p in d.glob("wav_*.wav"):
            idx = wav_index(p)
            if idx >= 0:
                files[idx] = p
        if not files:
            return []
        if self.expected_idx is None:
            unseen = [i for i, p in files.items() if p not in self.seen]
            if not unseen:
                return []
            self.expected_idx = min(unseen)
        out: list[Path] = []
        while True:
            p = files.get(self.expected_idx)
            if p is None:
                break
            if p in self.seen:
                self.expected_idx += 1
                continue
            if not wav_file_ready(p):
                break
            self.seen.add(p)
            out.append(p)
            self.expected_idx += 1
        return out
