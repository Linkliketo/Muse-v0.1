"""GET /api/v1/models access evaluation tests."""

from __future__ import annotations

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import ModelSeries, ModelVersion
from tests.helpers import register_user


async def _muse_model(db: AsyncSession) -> ModelVersion:
    model = await db.get(ModelVersion, "1232aafd-84aa-5a11-8eb6-15560a00fcbb")
    assert model is not None
    return model


async def test_models_public_list_shape(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get("/api/v1/models")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "OK"
    items = body["data"]["items"]
    assert len(items) == 5
    assert {item["series_slug"] for item in items} == {"mirror", "muse", "mind", "sense", "world"}

    muse = next(item for item in items if item["model_key"] == "muse-rivus")
    assert muse["series_slug"] == "muse"
    assert muse["status"] == "released"
    assert muse["access_type"] == "free"
    assert muse["is_guest_allowed"] is True
    assert muse["is_download_allowed"] is False
    assert muse["is_mock"] is False
    assert muse["interaction_mode"] == "voice_direct"
    assert set(muse["delivery_types"]) == {"realtime_stream", "turn_mp4"}
    assert muse["output_video_mode"] == "2d_video"
    assert muse["render_mode"] == "video_mp4"
    assert muse["provider_type"] == "in_house"
    assert muse["adapter_type"] == "video_mp4"
    assert muse["can_use_now"] is True
    assert muse["required_action"] == "none"
    assert muse["is_ai_generated"] is True
    assert muse["non_commercial_notice"]
    # Other 4 series are public released mock placeholders, guest usable.
    for item in items:
        if item["model_key"] != "muse-rivus":
            assert item["status"] == "released"
            assert item["access_type"] == "free"
            assert item["is_guest_allowed"] is True
            assert item["is_download_allowed"] is False
            assert item["is_mock"] is True
            assert item["can_use_now"] is True
            assert item["required_action"] == "none"


def _muse_item(body: dict) -> dict:
    return next(
        item for item in body["data"]["items"] if item["model_key"] == "muse-rivus"
    )


async def test_free_model_guest_not_allowed_requires_login(
    api_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    model = await _muse_model(db_session)
    model.is_guest_allowed = False
    await db_session.commit()

    guest = await api_client.get("/api/v1/models")
    muse = _muse_item(guest.json())
    assert muse["can_use_now"] is False
    assert muse["required_action"] == "login"

    headers, _ = await register_user(api_client, email="user@example.com")
    logged = await api_client.get("/api/v1/models", headers=headers)
    muse_user = _muse_item(logged.json())
    assert muse_user["can_use_now"] is True
    assert muse_user["required_action"] == "none"


async def test_pass_required_model_for_guest_and_user(
    api_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    model = await _muse_model(db_session)
    model.access_type = "pass_required"
    await db_session.commit()

    guest = _muse_item((await api_client.get("/api/v1/models")).json())
    assert guest["can_use_now"] is False
    assert guest["required_action"] == "login"

    headers, _ = await register_user(api_client, email="passuser@example.com")
    logged = _muse_item((await api_client.get("/api/v1/models", headers=headers)).json())
    assert logged["can_use_now"] is False
    assert logged["required_action"] == "redeem_pass"


async def test_draft_and_maintenance_visibility(
    api_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    model = await _muse_model(db_session)
    model.status = "draft"
    await db_session.commit()
    hidden = (await api_client.get("/api/v1/models")).json()["data"]["items"]
    assert all(item["model_key"] != "muse-rivus" for item in hidden)

    model.status = "maintenance"
    await db_session.commit()
    maintenance = _muse_item((await api_client.get("/api/v1/models")).json())
    assert maintenance["can_use_now"] is False
    assert maintenance["required_action"] == "maintenance"


async def test_models_invalid_bearer_returns_401(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get(
        "/api/v1/models", headers={"Authorization": "Bearer invalid-token"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_TOKEN_INVALID"


async def test_all_five_series_have_released_featured_models(
    api_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    series = (
        await db_session.scalars(select(ModelSeries).order_by(ModelSeries.sort_order))
    ).all()
    assert [s.slug for s in series] == ["mirror", "muse", "mind", "sense", "world"]
    for item in series:
        assert item.featured_version_id
        model = await db_session.get(ModelVersion, item.featured_version_id)
        assert model is not None
        assert model.model_key == f"{item.slug}-rivus"
        assert model.version_tag == "0.1.0"
        assert model.status == "released"
        assert model.access_type == "free"
        assert model.is_guest_allowed is True
        assert model.is_download_allowed is False
        assert model.is_mock is (item.slug != "muse")
        assert model.adapter_type == ("video_mp4" if item.slug == "muse" else "mock")
