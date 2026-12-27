"""Admin model management, audit logs, and permissions tests (contract v0.2.0)."""

from __future__ import annotations

import json

import httpx
from sqlalchemy import func, select

from app.models.entities import AuditLog, ModelVersion
from tests.helpers import promote_to_admin, register_user

MODEL_ID = "1232aafd-84aa-5a11-8eb6-15560a00fcbb"


async def _admin_headers(api_client: httpx.AsyncClient, db_session, email="admin-m4@example.com"):
    headers, _ = await register_user(api_client, email=email)
    await promote_to_admin(db_session, email)
    return headers


async def test_admin_model_endpoints_permissions_and_existing_ai_fields(
    api_client: httpx.AsyncClient, db_session
) -> None:
    user_headers, _ = await register_user(api_client, email="plain-user-m4@example.com")
    admin_headers = await _admin_headers(api_client, db_session)

    unauth = await api_client.get("/api/v1/admin/models")
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "AUTH_REQUIRED"
    forbidden = await api_client.get("/api/v1/admin/models", headers=user_headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "AUTH_FORBIDDEN"
    forbidden_one = await api_client.get(
        f"/api/v1/admin/models/{MODEL_ID}", headers=user_headers
    )
    assert forbidden_one.status_code == 403
    forbidden_patch = await api_client.patch(
        f"/api/v1/admin/models/{MODEL_ID}",
        headers=user_headers,
        json={"is_download_allowed": True},
    )
    assert forbidden_patch.status_code == 403

    listed = await api_client.get("/api/v1/admin/models", headers=admin_headers)
    assert listed.status_code == 200
    items = listed.json()["data"]["items"]
    assert len(items) == 5
    assert all(item["is_ai_generated"] is True for item in items)
    assert all(item["non_commercial_notice"] for item in items)
    muse = next(item for item in items if item["id"] == MODEL_ID)
    for key in (
        "engine_config",
        "request_timeout_ms",
        "created_at",
        "updated_at",
        "is_download_allowed",
        "access_type",
        "status",
    ):
        assert key in muse
    assert muse["status"] == "released"

    one = await api_client.get(f"/api/v1/admin/models/{MODEL_ID}", headers=admin_headers)
    assert one.status_code == 200
    assert one.json()["data"]["model_key"] == "muse-rivus"

    missing = await api_client.get(
        "/api/v1/admin/models/00000000-0000-4000-8000-000000000000", headers=admin_headers
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "MODEL_NOT_FOUND"


async def test_admin_patch_updates_model_and_writes_audit_log(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers = await _admin_headers(api_client, db_session, "admin-patch@example.com")
    response = await api_client.patch(
        f"/api/v1/admin/models/{MODEL_ID}",
        headers=admin_headers,
        json={
            "access_type": "pass_required",
            "is_download_allowed": True,
            "engine_config": {"temperature": 0.7},
            "reason": "switch to pass mode",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["access_type"] == "pass_required"
    assert data["is_download_allowed"] is True
    assert data["engine_config"] == {"temperature": 0.7}
    assert data["is_ai_generated"] is True
    assert data["non_commercial_notice"]

    logs = (await db_session.scalars(select(AuditLog))).all()
    assert len(logs) == 1
    log = logs[0]
    assert log.action == "model.update"
    assert log.target_type == "model_version"
    assert log.target_id == MODEL_ID
    assert log.reason == "switch to pass mode"
    assert log.before_json["access_type"] == "free"
    assert log.after_json["access_type"] == "pass_required"
    assert log.after_json["is_download_allowed"] is True
    assert log.ip is not None

    # /models reflects the change (guest needs login; logged user needs pass).
    guest = await api_client.get("/api/v1/models")
    muse = next(
        m for m in guest.json()["data"]["items"] if m["model_key"] == "muse-rivus"
    )
    assert muse["access_type"] == "pass_required"
    assert muse["can_use_now"] is False
    assert muse["required_action"] == "login"

    # Only reason -> 400 VALIDATION_ERROR, no extra audit row.
    only_reason = await api_client.patch(
        f"/api/v1/admin/models/{MODEL_ID}",
        headers=admin_headers,
        json={"reason": "no actual change"},
    )
    assert only_reason.status_code == 400
    assert only_reason.json()["code"] == "VALIDATION_ERROR"
    assert await db_session.scalar(select(func.count()).select_from(AuditLog)) == 1

    # No-op update (same value) -> 200 without a new audit row.
    noop = await api_client.patch(
        f"/api/v1/admin/models/{MODEL_ID}",
        headers=admin_headers,
        json={"status": "released"},
    )
    assert noop.status_code == 200
    assert await db_session.scalar(select(func.count()).select_from(AuditLog)) == 1

    # Invalid enum values -> 422; unknown model -> 404.
    for bad in ({"status": "online"}, {"access_type": "paid"}):
        resp = await api_client.patch(
            f"/api/v1/admin/models/{MODEL_ID}", headers=admin_headers, json=bad
        )
        assert resp.status_code == 422
    unknown = await api_client.patch(
        "/api/v1/admin/models/00000000-0000-4000-8000-000000000000",
        headers=admin_headers,
        json={"is_download_allowed": False},
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "MODEL_NOT_FOUND"


async def test_admin_patch_quota_config_and_engine_config_null(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers = await _admin_headers(api_client, db_session, "admin-quota@example.com")

    invalid = await api_client.patch(
        f"/api/v1/admin/models/{MODEL_ID}",
        headers=admin_headers,
        json={"free_user_quota": {"daily_turns": 10}},
    )
    assert invalid.status_code == 422

    valid = await api_client.patch(
        f"/api/v1/admin/models/{MODEL_ID}",
        headers=admin_headers,
        json={
            "free_user_quota": {
                "daily_turns": 7,
                "daily_video_seconds": 30,
                "max_concurrency": 1,
            },
            "engine_config": None,
            "reason": "tighten free quota",
        },
    )
    assert valid.status_code == 200
    data = valid.json()["data"]
    assert data["free_user_quota"]["daily_turns"] == 7
    assert data["engine_config"] is None


async def test_pass_batch_creation_writes_audit_log_without_plaintext(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers = await _admin_headers(api_client, db_session, "admin-audit@example.com")
    created = await api_client.post(
        "/api/v1/admin/passes",
        headers=admin_headers,
        json={
            "batch_name": "Audit Batch",
            "note": "internal",
            "ticket_type": "swell_pass",
            "scope_type": "restricted",
            "allowed_targets": ["model:muse-rivus"],
            "quantity": 1,
        },
    )
    assert created.status_code == 201
    data = created.json()["data"]
    plain = data["passes"][0]["pass_plain"]
    batch_id = data["batch"]["id"]

    logs = (await db_session.scalars(select(AuditLog))).all()
    assert len(logs) == 1
    log = logs[0]
    assert log.action == "pass_batch.create"
    assert log.target_type == "pass_batch"
    assert log.target_id == batch_id
    assert log.before_json is None
    assert log.after_json["batch_name"] == "Audit Batch"
    assert plain not in json.dumps(log.after_json)
