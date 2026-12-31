from __future__ import annotations

import struct
from pathlib import Path

from services.session_bridge.wav_stream import WavStreamReader, wav_file_ready, wav_index


def _write_wav(path: Path, samples: int = 2, data_size_override: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = b"\x01\x00" * samples
    data_size = len(data) if data_size_override is None else data_size_override
    riff_size = 36 + len(data)
    hdr = (
        b"RIFF"
        + struct.pack("<I", riff_size)
        + b"WAVE"
        + b"fmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
        + b"data"
        + struct.pack("<I", data_size)
    )
    assert len(hdr) == 44
    path.write_bytes(hdr + data)


def test_wav_index_numeric() -> None:
    assert wav_index(Path("wav_2.wav")) == 2
    assert wav_index(Path("wav_10.wav")) == 10
    assert wav_index(Path("wav_1000.wav")) == 1000
    assert wav_index(Path("bad.wav")) == -1


def test_wav_file_ready_rejects_empty_or_streaming_header(tmp_path: Path) -> None:
    p = tmp_path / "wav_0.wav"
    _write_wav(p, samples=2, data_size_override=0)
    assert wav_file_ready(p) is False
    _write_wav(p, samples=2, data_size_override=0xFFFFFFFF)
    assert wav_file_ready(p) is False
    _write_wav(p, samples=2)
    assert wav_file_ready(p) is True
    # truncated payload must not be treated as ready
    p.write_bytes(p.read_bytes()[:-1])
    assert wav_file_ready(p) is False


def test_wav_stream_reader_numeric_order_0_to_12(tmp_path: Path) -> None:
    d = tmp_path / "round_000" / "tts_wav"
    d.mkdir(parents=True)
    # create in lexicographic order to mimic filesystem/glob discovery
    for idx in sorted(range(13), key=lambda i: f"wav_{i}.wav"):
        _write_wav(d / f"wav_{idx}.wav")
    reader = WavStreamReader(output_dir=tmp_path)
    got = [wav_index(p) for p in reader.poll()]
    assert got == list(range(13))


def test_wav_stream_reader_waits_for_missing_index(tmp_path: Path) -> None:
    d = tmp_path / "round_000" / "tts_wav"
    d.mkdir(parents=True)
    _write_wav(d / "wav_0.wav")
    _write_wav(d / "wav_2.wav")
    reader = WavStreamReader(output_dir=tmp_path)
    assert [wav_index(p) for p in reader.poll()] == [0]
    _write_wav(d / "wav_1.wav")
    assert [wav_index(p) for p in reader.poll()] == [1, 2]


def test_wav_stream_reader_limits_to_newest_round(tmp_path: Path) -> None:
    old = tmp_path / "round_000" / "tts_wav"
    new = tmp_path / "round_001" / "tts_wav"
    _write_wav(old / "wav_0.wav")
    _write_wav(old / "wav_1.wav")
    _write_wav(new / "wav_1000.wav")
    _write_wav(new / "wav_1001.wav")
    # make round_001 newer
    import os
    import time

    old_time = time.time() - 100
    for f in old.glob("wav_*.wav"):
        os.utime(f, (old_time, old_time))
    reader = WavStreamReader(output_dir=tmp_path)
    got = [wav_index(p) for p in reader.poll()]
    assert got == [1000, 1001]
