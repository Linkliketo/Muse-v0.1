"""Deterministic seed data for the 5 portal series and released model versions.

Used by the Alembic migrations and by SQLite-backed tests so both stay in sync.
Values follow PRD §2.2 (official taglines/colors), the model coverage document
(voice_direct, 2D video only, non-commercial research preview) and MUSE-M4-04
(all five Sentiluna series public/released on 2026-12-27; Muse has the real
engine placeholder while the other four are mock until engines are connected).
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

SERIES_ID_BY_SLUG = {item["slug"]: item["id"] for item in SERIES_SEED}

# Original Muse v0.1 seed (status=trial) kept stable for migration 0001; the
# release migration 0003 promotes it to `released` together with 4 new series.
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

_FREE_GUEST_QUOTA = {"daily_turns": 5, "daily_video_seconds": 30, "max_concurrency": 1}
_FREE_USER_QUOTA = {"daily_turns": 20, "daily_video_seconds": 120, "max_concurrency": 1}


def _mock_model(
    *,
    model_id: str,
    series_slug: str,
    model_key: str,
    display_name: str,
    description_zh: str,
    description_en: str,
) -> dict[str, Any]:
    return {
        "id": model_id,
        "series_id": SERIES_ID_BY_SLUG[series_slug],
        "model_key": model_key,
        "version_tag": "0.1.0",
        "tier": "rivus",
        "status": "released",
        "access_type": "free",
        "is_guest_allowed": True,
        "free_guest_quota": dict(_FREE_GUEST_QUOTA),
        "free_user_quota": dict(_FREE_USER_QUOTA),
        "default_quota_config": dict(_FREE_USER_QUOTA),
        "display_name_zh": display_name,
        "display_name_en": display_name,
        "description_zh": description_zh,
        "description_en": description_en,
        "interaction_mode": "voice_direct",
        "delivery_types": ["realtime_stream", "turn_mp4"],
        "input_modalities": ["audio"],
        "output_modalities": ["text", "audio", "video"],
        "output_video_mode": "2d_video",
        "provider_type": "in_house",
        "adapter_type": "mock",
        "render_mode": "video_mp4",
        "is_zh_supported": True,
        "is_download_allowed": False,
        "is_mock": True,
        "engine_config": None,
        "request_timeout_ms": {"asr_ms": 30000, "text_ms": 60000, "video_ms": 90000},
    }


_RELEASED_MUSE = {
    **MUSE_MODEL_SEED,
    "status": "released",
    "free_guest_quota": dict(_FREE_GUEST_QUOTA),
    "free_user_quota": dict(_FREE_USER_QUOTA),
    "default_quota_config": dict(_FREE_USER_QUOTA),
}

# Final released state for all 5 Sentiluna series (MUSE-M4-04).
RELEASED_MODEL_SEEDS: list[dict[str, Any]] = [
    _mock_model(
        model_id="cf0fdebd-05d3-590e-b7f4-e0a86ca7a566",
        series_slug="mirror",
        model_key="mirror-rivus",
        display_name="Mirror · Rivus",
        description_zh="Mirror 系列体验项（模型引擎待接入，当前为 Mock 占位）。",
        description_en="Mirror series preview entry (engine pending; mock placeholder for now).",
    ),
    _RELEASED_MUSE,
    _mock_model(
        model_id="8766e73c-552a-5ee5-a5dc-cf45ade1a21f",
        series_slug="mind",
        model_key="mind-rivus",
        display_name="Mind · Rivus",
        description_zh="Mind 系列体验项（模型引擎待接入，当前为 Mock 占位）。",
        description_en="Mind series preview entry (engine pending; mock placeholder for now).",
    ),
    _mock_model(
        model_id="9101a19d-07d3-592e-8031-501089a16e7b",
        series_slug="sense",
        model_key="sense-rivus",
        display_name="Sense · Rivus",
        description_zh="Sense 系列体验项（模型引擎待接入，当前为 Mock 占位）。",
        description_en="Sense series preview entry (engine pending; mock placeholder for now).",
    ),
    _mock_model(
        model_id="6378613c-79f7-59fa-a52b-d2c229a4611e",
        series_slug="world",
        model_key="world-rivus",
        display_name="World · Rivus",
        description_zh="World 系列体验项（模型引擎待接入，当前为 Mock 占位）。",
        description_en="World series preview entry (engine pending; mock placeholder for now).",
    ),
]



SERIES_MODEL_ID_BY_SLUG = {
    "mirror": "cf0fdebd-05d3-590e-b7f4-e0a86ca7a566",
    "muse": "1232aafd-84aa-5a11-8eb6-15560a00fcbb",
    "mind": "8766e73c-552a-5ee5-a5dc-cf45ade1a21f",
    "sense": "9101a19d-07d3-592e-8031-501089a16e7b",
    "world": "6378613c-79f7-59fa-a52b-d2c229a4611e",
}


async def seed_models(session: AsyncSession) -> None:
    """Insert the 5 series + 5 released model versions idempotently and set featured pointers."""
    for item in SERIES_SEED:
        if await session.get(ModelSeries, item["id"]) is None:
            session.add(ModelSeries(**item))
    for item in RELEASED_MODEL_SEEDS:
        existing = await session.get(ModelVersion, item["id"])
        if existing is None:
            session.add(ModelVersion(**item))
        else:
            existing.status = item["status"]
    await session.flush()
    for item in SERIES_SEED:
        series = await session.get(ModelSeries, item["id"])
        if series is not None:
            series.featured_version_id = SERIES_MODEL_ID_BY_SLUG[item["slug"]]
    await session.commit()

