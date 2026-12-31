"""CPU-only watermark + JPEG encoder for FlashHead slices (runs in a spawned worker process
so PIL/NumPy work never contends with the bridge producer/event loop GIL)."""
from __future__ import annotations

import io
import time
from pathlib import Path

import numpy as np

_WM_CACHE: dict[tuple[int, int], tuple] = {}


def _watermark_overlay(h: int, w: int):
    from PIL import Image, ImageDraw, ImageFont

    key = (h, w)
    cached = _WM_CACHE.get(key)
    if cached is not None:
        return cached
    font_path = None
    for cand in (
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
    ):
        if Path(cand).is_file():
            font_path = cand
            break
    font = None
    if font_path:
        try:
            font = ImageFont.truetype(font_path, 18)
        except Exception:
            font = ImageFont.load_default()
    else:
        font = ImageFont.load_default()
    text = "AI GENERATED"
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = w - tw - 14
    y = h - th - 14
    draw.rectangle([x - 6, y - 4, x + tw + 6, y + th + 4], fill=(0, 0, 0, 255))
    draw.text((x, y), text, fill=(255, 255, 255, 255), font=font)
    arr = np.asarray(canvas)
    alpha = arr[..., 3]
    ys, xs = np.where(alpha > 0)
    if len(ys) == 0:
        cached = (0, 0, 0, 0, np.zeros((0, 0, 3), dtype=np.float32), np.zeros((0, 0, 1), dtype=np.float32))
    else:
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        rgb = arr[y0:y1, x0:x1, :3].astype(np.float32)
        a = arr[y0:y1, x0:x1, 3:4].astype(np.float32) / 255.0
        cached = (y0, y1, x0, x1, rgb, a)
    _WM_CACHE[key] = cached
    return cached


def encode_slice(frames: np.ndarray, quality: int = 85, add_watermark: bool = True):
    """Apply watermark (optional) and encode frames to JPEG bytes.

    Returns (jpegs, watermark_ms, jpeg_ms)."""
    from PIL import Image

    wm_ms = 0.0
    out = frames
    if add_watermark:
        t0 = time.perf_counter()
        try:
            h, w = int(frames.shape[1]), int(frames.shape[2])
            y0, y1, x0, x1, rgb, a = _watermark_overlay(h, w)
            if y1 > y0:
                out = frames.copy()
                patch = out[:, y0:y1, x0:x1].astype(np.float32)
                out[:, y0:y1, x0:x1] = np.clip(patch * (1.0 - a) + rgb * a, 0, 255).astype(np.uint8)
        except Exception:
            out = frames
        wm_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    jpegs: list[bytes] = []
    for i in range(out.shape[0]):
        buf = io.BytesIO()
        Image.fromarray(out[i]).save(buf, format="JPEG", quality=quality)
        jpegs.append(buf.getvalue())
    jpeg_ms = (time.perf_counter() - t1) * 1000.0
    return jpegs, round(wm_ms, 1), round(jpeg_ms, 1)
