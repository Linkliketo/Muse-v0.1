"""Upload size limits and magic-byte type detection (no trust in client MIME)."""

from __future__ import annotations

from fastapi import UploadFile

from app.core.errors import AppError, ErrorCode

READ_CHUNK = 1024 * 1024


async def read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    buffer = bytearray()
    while True:
        chunk = await upload.read(READ_CHUNK)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise AppError(
                413,
                ErrorCode.FILE_TOO_LARGE,
                f"file exceeds maximum size of {max_bytes} bytes",
            )
    return bytes(buffer)


def detect_image_type(data: bytes) -> tuple[str, str] | None:
    """Return (extension, mime_type) for JPG/PNG/WebP, else None."""
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    return None


def detect_audio_type(data: bytes, *, allow_webm: bool = False) -> tuple[str, str] | None:
    """Return (extension, mime_type) for WAV/MP3/OGG (and optionally WebM)."""
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return ".wav", "audio/wav"
    if len(data) >= 4 and data[:4] == b"OggS":
        return ".ogg", "audio/ogg"
    if len(data) >= 3 and data[:3] == b"ID3":
        return ".mp3", "audio/mpeg"
    if len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        return ".mp3", "audio/mpeg"
    if allow_webm and len(data) >= 4 and data[:4] == b"\x1a\x45\xdf\xa3":
        return ".webm", "audio/webm"
    return None
