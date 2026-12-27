"""Deterministic seed data for the 5 portal series and the Muse v0.1 model.

Used by the Alembic M1 migration and by SQLite-backed tests so both stay in
sync. Values follow PRD §2.2 (official taglines/colors) and the model coverage
document (voice_direct, 2D video only, non-commercial research preview).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import ModelSeries, ModelVersion

SERIES_SEED: list[dict[str, Any]] = [
    {
        "id": "03c3c285-39e3-55bb-83ed-3efbd641cc55",
        "slug": "mirror",
        "name_zh": "Mirror",
        "name_en": "Mirror",
        "tagline_zh": "你的表情，被实时映照。",
        "tagline_en": "Your expressions, mirrored in real time.",
        "color_start": "#9DBBF7",
        "color_end": "#E4EEFF",
        "sort_order": 1,
    },
    {
        "id": "f4c7526b-916a-5d36-b9f5-d73c3c828a6b",
        "slug": "muse",
        "name_zh": "Muse",
        "name_en": "Muse",
        "tagline_zh": "一个鲜活的交流存在，无论 2D 还是 3D。",
        "tagline_en": "A living presence, in 2D or 3D.",
        "color_start": "#F2AFCB",
        "color_end": "#FCE5EF",
        "sort_order": 2,
    },
    {
        "id": "bf0168d0-cbdf-5a40-92eb-346aa87b2767",
        "slug": "mind",
        "name_zh": "Mind",
        "name_en": "Mind",
        "tagline_zh": "统一视觉、声音与语言的多模态心智。",
        "tagline_en": "One multimodal mind for vision, voice, and language.",
        "color_start": "#B39DEE",
        "color_end": "#ECE5FD",
        "sort_order": 3,
    },
    {
        "id": "7b604ba3-993c-574d-8ad8-f42cb61aaf56",
        "slug": "sense",
        "name_zh": "Sense",
        "name_en": "Sense",
        "tagline_zh": "读懂每一段信号背后的情绪状态。",
        "tagline_en": "The emotional state behind every signal.",
        "color_start": "#85D8C1",
        "color_end": "#E0F8F0",
        "sort_order": 4,
    },
    {
        "id": "79bd56c9-ead5-54fe-b71b-4e2ffbad9a87",
        "slug": "world",
        "name_zh": "World",
        "name_en": "World",
        "tagline_zh": "推演情绪与交互接下来如何展开。",
        "tagline_en": "Simulating how feelings and interactions unfold.",
        "color_start": "#F3C58F",
        "color_end": "#FDF0DC",
        "sort_order": 5,
    },
]

MUSE_MODEL_SEED: dict[str, Any] = {
    "id": "1232aafd-84aa-5a11-8eb6-15560a00fcbb",
    "series_id": "f4c7526b-916a-5d36-b9f5-d73c3c828a6b",
    "model_key": "muse-rivus",
    "version_tag": "0.1.0",
    "tier": "rivus",
    "status": "trial",
    "access_type": "free",
    "is_guest_allowed": True,
    "free_guest_quota": {"daily_turns": 5, "daily_video_seconds": 30, "max_concurrency": 1},
    "free_user_quota": {"daily_turns": 20, "daily_video_seconds": 120, "max_concurrency": 1},
    "default_quota_config": {"daily_turns": 20, "daily_video_seconds": 120, "max_concurrency": 1},
    "display_name_zh": "Muse · Rivus",
    "display_name_en": "Muse · Rivus",
    "description_zh": "语音直通 2D 数字人体验（MiniCPM-o 4.5 + SoulX-FlashHead Lite）。",
    "description_en": "Voice-direct 2D digital human experience (MiniCPM-o 4.5 + SoulX-FlashHead Lite).",
    "interaction_mode": "voice_direct",
    "delivery_types": ["realtime_stream", "turn_mp4"],
    "input_modalities": ["audio"],
    "output_modalities": ["text", "audio", "video"],
    "output_video_mode": "2d_video",
    "provider_type": "in_house",
    "adapter_type": "video_mp4",
    "render_mode": "video_mp4",
    "is_zh_supported": True,
    "is_download_allowed": False,
    "is_mock": False,
    "engine_config": None,
    "request_timeout_ms": {"asr_ms": 30000, "text_ms": 60000, "video_ms": 90000},
}


async def seed_models(session: AsyncSession) -> None:
    """Insert the 5 series and the Muse model if the tables are empty."""
    existing = await session.get(ModelSeries, SERIES_SEED[0]["id"])
    if existing is None:
        for item in SERIES_SEED:
            session.add(ModelSeries(**item))
    if await session.get(ModelVersion, MUSE_MODEL_SEED["id"]) is None:
        session.add(ModelVersion(**MUSE_MODEL_SEED))
    await session.commit()
