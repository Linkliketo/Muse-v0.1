"""M5 pass applications + admin approve/reject/grant tests."""

from __future__ import annotations

import json
import uuid

import httpx
from sqlalchemy import func, select

from app.models.entities import AuditLog, Pass, PassApplication, PassGrant
from app.services.crypto_service import decrypt_pass_plain
from tests.helpers import (
    RecordingEmailSender,
    promote_to_admin,
    register_user,
)


def _sender(client: httpx.AsyncClient) -> RecordingEmailSender:
    return client._transport.app.state.email_sender


def _application_body(**overrides) -> dict:
    body = {
        "contact_email": "Applicant@Example.com",
        "real_name": "张三",
        "organization": "中国地质大学",
        "department": "计算机学院",
        "identity_type": "student",
        "education_info": "学号 20260001，研究方向语音交互",
        "reason": "用于非商业科研预览与教学演示",
        "requested_series": ["muse", "mirror", "muse"],
    }
    body.update(overrides)
    return body


async def _admin(api_client: httpx.AsyncClient, db_session, email: str = "admin-m5@example.com"):
    headers, data = await register_user(api_client, email=email)
    await promote_to_admin(db_session, email)
    return headers, data


async def _submit(api_client: httpx.AsyncClient, headers: dict, **overrides) -> dict:
    response = await api_client.post(
        "/api/v1/pass-applications", headers=headers, json=_application_body(**overrides)
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def _create_pass(api_client: httpx.AsyncClient, admin_headers: dict, **overrides) -> dict:
    body = {
        "batch_name": "M5 Grant Batch",
        "ticket_type": "swell_pass",
        "scope_type": "unrestricted",
        "allowed_targets": [],
        "quantity": 1,
        "max_activations": 1,
        "duration_hours": 24,
    }
    body.update(overrides)
    response = await api_client.post("/api/v1/admin/passes", headers=admin_headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]["passes"][0]


async def test_submit_list_duplicate_and_validation(
    api_client: httpx.AsyncClient,
) -> None:
    unauth = await api_client.post("/api/v1/pass-applications", json=_application_body())
    assert unauth.status_code == 401

    headers, data = await register_user(api_client, email="app-user@example.com")
    created = await _submit(api_client, headers)
    assert created["status"] == "pending"
    assert created["user_id"] == data["user"]["id"]
    assert created["contact_email"] == "applicant@example.com"
    assert created["requested_series"] == ["muse", "mirror"]  # whitelist + dedupe
    assert created["review_note"] is None
    assert created["delivery_mode"] is None
    assert created["reviewed_at"] is None

    mine = await api_client.get("/api/v1/pass-applications/me", headers=headers)
    assert mine.status_code == 200
    assert [item["id"] for item in mine.json()["data"]["items"]] == [created["id"]]

    duplicate = await api_client.post(
        "/api/v1/pass-applications", headers=headers, json=_application_body()
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "PASS_APPLICATION_PENDING"

    invalid_cases = [
        _application_body(identity_type="hacker"),
        _application_body(requested_series=["unknown"]),
        _application_body(contact_email="not-an-email"),
        _application_body(real_name="   "),
        _application_body(education_info="x" * 1001),
        _application_body(reason="x" * 1001),
        _application_body(organization="x" * 129),
    ]
    for bad in invalid_cases:
        resp = await api_client.post(
            "/api/v1/pass-applications", headers=headers, json=bad
        )
        assert resp.status_code == 422, bad


async def test_admin_list_permissions_and_status_filter(
    api_client: httpx.AsyncClient, db_session
) -> None:
    headers_a, _ = await register_user(api_client, email="app-a@example.com")
    headers_b, _ = await register_user(api_client, email="app-b@example.com")
    admin_headers, _ = await _admin(api_client, db_session)
    app_a = await _submit(api_client, headers_a, real_name="Alice")
    app_b = await _submit(api_client, headers_b, real_name="Bob")

    assert (await api_client.get("/api/v1/admin/pass-applications")).status_code == 401
    forbidden = await api_client.get("/api/v1/admin/pass-applications", headers=headers_a)
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "AUTH_FORBIDDEN"

    listed = await api_client.get("/api/v1/admin/pass-applications", headers=admin_headers)
    assert listed.status_code == 200
    items = listed.json()["data"]["items"]
    assert len(items) == 2
    by_id = {item["id"]: item for item in items}
    assert by_id[app_a["id"]]["user_email"] == "app-a@example.com"
    assert by_id[app_a["id"]]["education_info"] == "学号 20260001，研究方向语音交互"
    assert by_id[app_b["id"]]["user_email"] == "app-b@example.com"

    rejected = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_b['id']}/reject",
        headers=admin_headers,
        json={"reason": "信息不完整"},
    )
    assert rejected.status_code == 200

    pending = await api_client.get(
        "/api/v1/admin/pass-applications?status=pending", headers=admin_headers
    )
    assert [i["id"] for i in pending.json()["data"]["items"]] == [app_a["id"]]
    rejected_list = await api_client.get(
        "/api/v1/admin/pass-applications?status=rejected", headers=admin_headers
    )
    assert [i["id"] for i in rejected_list.json()["data"]["items"]] == [app_b["id"]]


async def test_approve_account_mode_reveals_plaintext_only_to_owner_and_redeem(
    api_client: httpx.AsyncClient, db_session, api_settings
) -> None:
    admin_headers, admin_data = await _admin(api_client, db_session)
    user_headers, user_data = await register_user(api_client, email="acct-app@example.com")
    other_headers, _ = await register_user(api_client, email="acct-other@example.com")
    application = await _submit(api_client, user_headers)
    pass_created = await _create_pass(api_client, admin_headers)
    plain = pass_created["pass_plain"]
    masked = pass_created["masked_pass"]

    approve = await api_client.post(
        f"/api/v1/admin/pass-applications/{application['id']}/approve",
        headers=admin_headers,
        json={
            "pass_id": pass_created["id"],
            "delivery_mode": "account",
            "note": "欢迎体验",
        },
    )
    assert approve.status_code == 200, approve.text
    grant = approve.json()["data"]
    assert grant["application_id"] == application["id"]
    assert grant["pass_id"] == pass_created["id"]
    assert grant["user_id"] == user_data["user"]["id"]
    assert grant["delivery_mode"] == "account"
    assert grant["masked_pass"] == masked
    assert grant["status"] == "unclaimed"
    assert grant["emailed_at"] is None
    assert "pass_plain" not in grant
    assert plain not in approve.text
    # account mode sends no email
    assert _sender(api_client).messages_to(application["contact_email"]) == []

    # Application becomes approved with note; no plaintext there.
    mine = await api_client.get("/api/v1/pass-applications/me", headers=user_headers)
    app_data = mine.json()["data"]["items"][0]
    assert app_data["status"] == "approved"
    assert app_data["delivery_mode"] == "account"
    assert app_data["review_note"] == "欢迎体验"
    assert app_data["reviewed_at"]
    assert plain not in mine.text

    # Owner sees plaintext in both account summary and pass-grants; other user sees nothing.
    grants = await api_client.get("/api/v1/account/pass-grants", headers=user_headers)
    assert grants.status_code == 200
    items = grants.json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["pass_plain"] == plain
    assert items[0]["status"] == "unclaimed"
    summary = await api_client.get("/api/v1/account/summary", headers=user_headers)
    assert summary.json()["data"]["granted_passes"][0]["pass_plain"] == plain

    other_grants = await api_client.get("/api/v1/account/pass-grants", headers=other_headers)
    assert other_grants.status_code == 200
    assert other_grants.json()["data"]["items"] == []
    assert plain not in other_grants.text

    # Encryption at rest: grant + pass plaintext stored only as Fernet ciphertext.
    grants_rows = (await db_session.scalars(select(PassGrant))).all()
    assert len(grants_rows) == 1
    stored_grant = grants_rows[0]
    assert stored_grant.pass_plain_encrypted != plain
    assert plain not in stored_grant.pass_plain_encrypted
    assert decrypt_pass_plain(api_settings, stored_grant.pass_plain_encrypted) == plain
    pass_row = await db_session.get(Pass, pass_created["id"])
    assert pass_row.pass_plain_encrypted != plain
    assert plain not in pass_row.pass_plain_encrypted
    assert decrypt_pass_plain(api_settings, pass_row.pass_plain_encrypted) == plain

    # Audit log records approve without plaintext.
    logs = (await db_session.scalars(select(AuditLog))).all()
    approve_logs = [l for l in logs if l.action == "pass_application.approve"]
    assert len(approve_logs) == 1
    log = approve_logs[0]
    assert log.admin_user_id == admin_data["user"]["id"]
    assert log.target_type == "pass_application"
    assert log.target_id == application["id"]
    assert log.before_json["status"] == "pending"
    assert log.after_json["status"] == "approved"
    assert log.after_json["delivery_mode"] == "account"
    assert plain not in json.dumps(log.after_json)
    assert log.reason == "欢迎体验"

    # Redeem with the revealed plaintext -> grant becomes claimed and plaintext disappears.
    redeem = await api_client.post(
        "/api/v1/passes/redeem",
        headers={**user_headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"pass_plain": plain},
    )
    assert redeem.status_code == 200, redeem.text
    claimed = (await api_client.get("/api/v1/account/pass-grants", headers=user_headers)).json()[
        "data"
    ]["items"][0]
    assert claimed["status"] == "claimed"
    assert claimed["pass_plain"] is None
    assert claimed["claimed_at"]


async def test_grant_conflicts_and_approve_permissions(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    user_a, _ = await register_user(api_client, email="grant-a@example.com")
    user_b, _ = await register_user(api_client, email="grant-b@example.com")
    app_a = await _submit(api_client, user_a, contact_email="grant-a@example.com")
    app_b = await _submit(api_client, user_b, contact_email="grant-b@example.com")
    pass_created = await _create_pass(api_client, admin_headers)

    # Non-admin/unauth cannot approve or reject.
    unauth = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_a['id']}/approve",
        json={"pass_id": pass_created["id"], "delivery_mode": "account"},
    )
    assert unauth.status_code == 401
    forbidden = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_a['id']}/approve",
        headers=user_a,
        json={"pass_id": pass_created["id"], "delivery_mode": "account"},
    )
    assert forbidden.status_code == 403

    unknown_app = await api_client.post(
        f"/api/v1/admin/pass-applications/{uuid.uuid4()}/approve",
        headers=admin_headers,
        json={"pass_id": pass_created["id"], "delivery_mode": "account"},
    )
    assert unknown_app.status_code == 404
    assert unknown_app.json()["code"] == "RESOURCE_NOT_FOUND"

    unknown_pass = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_a['id']}/approve",
        headers=admin_headers,
        json={"pass_id": str(uuid.uuid4()), "delivery_mode": "account"},
    )
    assert unknown_pass.status_code == 404
    assert unknown_pass.json()["code"] == "PASS_NOT_FOUND"

    ok = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_a['id']}/approve",
        headers=admin_headers,
        json={"pass_id": pass_created["id"], "delivery_mode": "account"},
    )
    assert ok.status_code == 200

    # Same pass cannot be granted to another application.
    reused = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_b['id']}/approve",
        headers=admin_headers,
        json={"pass_id": pass_created["id"], "delivery_mode": "account"},
    )
    assert reused.status_code == 409
    assert reused.json()["code"] == "PASS_GRANT_UNAVAILABLE"
    # App B remains pending and can be rejected/approved later.
    mine_b = (await api_client.get("/api/v1/pass-applications/me", headers=user_b)).json()[
        "data"
    ]["items"][0]
    assert mine_b["status"] == "pending"

    # Approving an already approved application -> 409 not pending.
    again = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_a['id']}/approve",
        headers=admin_headers,
        json={"pass_id": pass_created["id"], "delivery_mode": "account"},
    )
    assert again.status_code == 409
    assert again.json()["code"] == "PASS_APPLICATION_NOT_PENDING"

    # Non-unused passes are unavailable.
    revoked_pass = await _create_pass(api_client, admin_headers, batch_name="Revoked")
    revoked_row = await db_session.get(Pass, revoked_pass["id"])
    revoked_row.status = "revoked"
    await db_session.commit()
    revoked_attempt = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_b['id']}/approve",
        headers=admin_headers,
        json={"pass_id": revoked_pass["id"], "delivery_mode": "account"},
    )
    assert revoked_attempt.status_code == 409
    assert revoked_attempt.json()["code"] == "PASS_GRANT_UNAVAILABLE"

    expired_pass = await _create_pass(api_client, admin_headers, batch_name="Expired")
    # Set redeem deadline in the past directly (simulate expired unused pass).
    from app.core.time import utcnow
    from datetime import timedelta

    expired_row = await db_session.get(Pass, expired_pass["id"])
    expired_row.redeem_deadline_at = utcnow() - timedelta(hours=1)
    await db_session.commit()
    expired_attempt = await api_client.post(
        f"/api/v1/admin/pass-applications/{app_b['id']}/approve",
        headers=admin_headers,
        json={"pass_id": expired_pass["id"], "delivery_mode": "account"},
    )
    assert expired_attempt.status_code == 409
    assert expired_attempt.json()["code"] == "PASS_GRANT_UNAVAILABLE"


async def test_approve_email_mode_and_failure_rollback(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    user_headers, _ = await register_user(api_client, email="email-app@example.com")
    application = await _submit(
        api_client, user_headers, contact_email="recipient@example.com"
    )
    pass_created = await _create_pass(api_client, admin_headers, batch_name="Email Batch")
    plain = pass_created["pass_plain"]

    # Simulate SMTP failure: approval must roll back completely.
    sender = _sender(api_client)
    sender.fail_next = True
    failed = await api_client.post(
        f"/api/v1/admin/pass-applications/{application['id']}/approve",
        headers=admin_headers,
        json={"pass_id": pass_created["id"], "delivery_mode": "email", "note": "请查收"},
    )
    assert failed.status_code == 503
    assert failed.json()["code"] == "EMAIL_SEND_FAILED"
    assert plain not in failed.text

    mine = await api_client.get("/api/v1/pass-applications/me", headers=user_headers)
    app_data = mine.json()["data"]["items"][0]
    assert app_data["status"] == "pending"
    assert app_data["delivery_mode"] is None
    assert app_data["review_note"] is None
    assert await db_session.scalar(select(func.count()).select_from(PassGrant)) == 0
    pass_row = await db_session.get(Pass, pass_created["id"])
    await db_session.refresh(pass_row)
    assert pass_row.status == "unused"
    assert pass_row.activated_count == 0
    audit_count = await db_session.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.action == "pass_application.approve")
    )
    assert audit_count == 0

    # Retry with sender working -> success; email contains plaintext + invite link.
    # Clear per-account rate limit not needed (admin approve isn't rate limited).
    retried = await api_client.post(
        f"/api/v1/admin/pass-applications/{application['id']}/approve",
        headers=admin_headers,
        json={"pass_id": pass_created["id"], "delivery_mode": "email", "note": "请查收"},
    )
    assert retried.status_code == 200, retried.text
    grant = retried.json()["data"]
    assert grant["delivery_mode"] == "email"
    assert grant["emailed_at"] is not None
    assert grant["status"] == "unclaimed"
    assert plain not in retried.text

    messages = sender.messages_to("recipient@example.com")
    assert len(messages) == 1
    assert plain in messages[0]["body"]
    assert f"/redeem?pass={plain}" in messages[0]["body"]
    assert "Non-commercial research preview" in messages[0]["body"]

    # Email-mode grant never exposes plaintext in account endpoints.
    grants = await api_client.get("/api/v1/account/pass-grants", headers=user_headers)
    item = grants.json()["data"]["items"][0]
    assert item["delivery_mode"] == "email"
    assert item["status"] == "unclaimed"
    assert item["pass_plain"] is None
    assert plain not in grants.text

    # Can still redeem using the plaintext received by email.
    redeem = await api_client.post(
        "/api/v1/passes/redeem",
        headers={**user_headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"pass_plain": plain},
    )
    assert redeem.status_code == 200, redeem.text
    claimed = (await api_client.get("/api/v1/account/pass-grants", headers=user_headers)).json()[
        "data"
    ]["items"][0]
    assert claimed["status"] == "claimed"
    assert claimed["pass_plain"] is None


async def test_reject_requires_reason_and_writes_audit(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, admin_data = await _admin(api_client, db_session)
    user_headers, _ = await register_user(api_client, email="reject-app@example.com")
    application = await _submit(api_client, user_headers)

    for bad_body in ({}, {"reason": ""}, {"reason": "   "}):
        bad = await api_client.post(
            f"/api/v1/admin/pass-applications/{application['id']}/reject",
            headers=admin_headers,
            json=bad_body,
        )
        assert bad.status_code == 422

    rejected = await api_client.post(
        f"/api/v1/admin/pass-applications/{application['id']}/reject",
        headers=admin_headers,
        json={"reason": "教育资格信息无法核验"},
    )
    assert rejected.status_code == 200, rejected.text
    data = rejected.json()["data"]
    assert data["status"] == "rejected"
    assert data["review_note"] == "教育资格信息无法核验"
    assert data["reviewed_at"]

    again = await api_client.post(
        f"/api/v1/admin/pass-applications/{application['id']}/reject",
        headers=admin_headers,
        json={"reason": "再次拒绝"},
    )
    assert again.status_code == 409
    assert again.json()["code"] == "PASS_APPLICATION_NOT_PENDING"

    logs = (await db_session.scalars(select(AuditLog))).all()
    reject_logs = [l for l in logs if l.action == "pass_application.reject"]
    assert len(reject_logs) == 1
    assert reject_logs[0].reason == "教育资格信息无法核验"
    assert reject_logs[0].after_json["status"] == "rejected"
    assert reject_logs[0].admin_user_id == admin_data["user"]["id"]

    # After rejection the user may submit a new pending application.
    new_app = await _submit(api_client, user_headers, reason="补充材料后重新申请")
    assert new_app["status"] == "pending"
    mine = await api_client.get("/api/v1/pass-applications/me", headers=user_headers)
    statuses = {item["id"]: item["status"] for item in mine.json()["data"]["items"]}
    assert statuses[application["id"]] == "rejected"
    assert statuses[new_app["id"]] == "pending"
