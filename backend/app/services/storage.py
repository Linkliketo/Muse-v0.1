"""Local file storage outside the repository (STORAGE_ROOT / UPLOAD_DIR).

File keys are opaque relative paths. Every read/write resolves the final path
and verifies it stays inside the upload root (path-traversal protection).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

from app.core.errors import AppError, ErrorCode


class StorageService:
    def __init__(self, upload_dir: Path, output_dir: Path | None = None) -> None:
        self.upload_dir = upload_dir.resolve()
        self.output_dir = output_dir.resolve() if output_dir is not None else None

    def resolve_key(self, file_key: str) -> Path:
        if not file_key or Path(file_key).is_absolute():
            raise ValueError("invalid file key")
        if file_key.startswith("outputs/"):
            if self.output_dir is None:
                raise ValueError("output root is not configured")
            relative = file_key[len("outputs/") :]
            if not relative:
                raise ValueError("invalid file key")
            candidate = (self.output_dir / relative).resolve()
            if not candidate.is_relative_to(self.output_dir):
                raise ValueError("file key escapes output root")
            return candidate
        candidate = (self.upload_dir / file_key).resolve()
        if not candidate.is_relative_to(self.upload_dir):
            raise ValueError("file key escapes upload root")
        return candidate

    async def save_bytes(self, file_key: str, data: bytes) -> Path:
        path = self.resolve_key(file_key)
        await asyncio.to_thread(self._write, path, data)
        return path

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def delete(self, file_key: str) -> None:
        try:
            path = self.resolve_key(file_key)
        except ValueError:
            return
        await asyncio.to_thread(self._unlink, path)

    @staticmethod
    def _unlink(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    async def existing_path(self, file_key: str) -> Path:
        try:
            path = self.resolve_key(file_key)
        except ValueError as exc:
            raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "media not found") from exc
        exists = await asyncio.to_thread(path.is_file)
        if not exists:
            raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "media not found")
        return path

    async def iter_range(
        self, path: Path, *, start: int, length: int, chunk_size: int = 256 * 1024
    ) -> AsyncIterator[bytes]:
        handle = await asyncio.to_thread(path.open, "rb")
        try:
            await asyncio.to_thread(handle.seek, start)
            remaining = length
            while remaining > 0:
                chunk = await asyncio.to_thread(handle.read, min(chunk_size, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk
        finally:
            await asyncio.to_thread(handle.close)
