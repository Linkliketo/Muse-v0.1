"""M5 E2E: education pass applications + admin approve/reject/grant.

Live backend 127.0.0.1:8000 + shared MySQL 5.7/Redis (EMAIL_SENDER=stub).
Tests are ordered within this module (shared user_a/user_b applications):
  1) submit validation / me isolation
  2) admin account-mode approve, encrypted storage, IDOR isolation, redeem -> claimed
  3) email-mode approve, concurrent approve same application/pass, reject + audit
No plaintext pass / verification codes are printed.
"""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import threading
import uuid

import pytest

from conftest import E2eUser, db_cursor, load_root_env

STATE: dict[str, str] = {}


def _submit(http, user: E2eUser, **overrides):
    payload = {
        "contact_email": user.email,
        "real_name": "E2E Tester",
        "organization": "CUG",
        "department": "CS",
        "identity_type": "student",
        "education_info": "student-id-2026, research: digital human",
        "reason": "For non-commercial research preview testing",
        "requested_series": ["muse", "world"],
    }
    payload.update(overrides)
    return http.post("/pass-applications", headers=user.headers, json=payload)


def _create_pass(http, admin: E2eUser, **overrides) -> dict:
    payload = {
        "batch_name": f"pr-m5-{uuid.uuid4().hex[:10]}",
        "ticket_type": "swell_pass",
        "scope_type": "restricted",
        "allowed_targets": ["series:muse"],
        "quantity": 1,
        "max_activations": 1,
        "duration_hours": 24,
    }
    payload.update(overrides)
    resp = http.post("/admin/passes", headers=admin.headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["passes"][0]


def _decrypt_db_ciphertext(ciphertext: str) -> str:
    """Decrypt test pass ciphertext with env key to verify Fernet encryption at rest."""
    try:
        from cryptography.fernet import Fernet
    except ImportError:  # pragma: no cover
        pytest.skip("cryptography not available in test interpreter (use backend/.venv)")
    env = load_root_env()
    seed = (env.get("PASS_ENCRYPTION_KEY") or "").strip() or env.get("JWT_SECRET_KEY") or ""
    if not seed:
        pytest.skip("PASS_ENCRYPTION_KEY/JWT_SECRET_KEY not available")
    key = base64.urlsafe_b64encode(hashlib.sha256(seed.encode("utf-8")).digest())
    return Fernet(key).decrypt(ciphertext.encode("ascii")).decode("utf-8")


def _audit_rows(target_id: str, action: str) -> list[dict]:
    with db_cursor() as cur:
        cur.execute(
            "SELECT * FROM audit_logs WHERE target_id=%s AND action=%s ORDER BY created_at ASC",
            (target_id, action),
        )
        return list(cur.fetchall())


def test_application_submit_validation_and_me_isolation(
    http, user_a: E2eUser, user_b: E2eUser, admin_user: E2eUser
) -> None:
    # Unauthenticated / non-admin are rejected.
    unauth = http.post(
        "/pass-applications",
        json={
            "contact_email": user_a.email,
            "real_name": "X",
            "organization": "CUG",
            "department": "CS",
            "identity_type": "student",
            "education_info": "info",
            "reason": "reason",
        },
    )
    assert unauth.status_code == 401
    assert http.get("/pass-applications/me").status_code == 401
    assert http.get("/admin/pass-applications", headers=user_b.headers).status_code == 403
    assert http.get("/admin/pass-applications").status_code == 401

    # Field validation (application layer + Pydantic).
    invalid_cases = [
        {"contact_email": "not-an-email"},
        {"identity_type": "hacker"},
        {"education_info": "x" * 1001},
        {"reason": "x" * 1001},
        {"real_name": "   "},
        {"requested_series": ["not-a-series"]},
        {"requested_series": ["muse", "mirror", "mind", "sense", "world", "muse"]},
    ]
    for overrides in invalid_cases:
        resp = _submit(http, user_a, **overrides)
        assert resp.status_code == 422, (overrides, resp.text)

    # Valid submission with duplicate series -> deduped.
    created = _submit(http, user_a, requested_series=["muse", "muse", "world"])
    assert created.status_code == 201, created.text
    app = created.json()["data"]
    assert app["status"] == "pending"
    assert app["user_id"] == user_a.id
    assert app["requested_series"] == ["muse", "world"]
    assert app["review_note"] is None and app["delivery_mode"] is None
    STATE["appA"] = app["id"]

    # One pending application per user.
    dup = _submit(http, user_a)
    assert dup.status_code == 409
    assert dup.json()["code"] == "PASS_APPLICATION_PENDING"

    # /me only returns own applications.
    mine_a = http.get("/pass-applications/me", headers=user_a.headers).json()["data"]["items"]
    assert any(item["id"] == STATE["appA"] for item in mine_a)
    mine_b = http.get("/pass-applications/me", headers=user_b.headers).json()["data"]["items"]
    assert all(item["id"] != STATE["appA"] for item in mine_b)

    # Admin list includes applicant info for admin only.
    listed = http.get("/admin/pass-applications?status=pending", headers=admin_user.headers)
    assert listed.status_code == 200, listed.text
    admin_items = {item["id"]: item for item in listed.json()["data"]["items"]}
    assert app["id"] in admin_items
    assert admin_items[app["id"]]["user_email"] == user_a.email


def test_admin_approve_account_mode_encryption_and_idor(
    http, admin_user: E2eUser, user_a: E2eUser, user_b: E2eUser
) -> None:
    pass_created = _create_pass(http, admin_user)
    plain = pass_created["pass_plain"]
    pass_id = pass_created["id"]

    # Encrypted at rest for newly generated passes.
    with db_cursor() as cur:
        cur.execute("SELECT pass_plain_encrypted FROM passes WHERE id=%s", (pass_id,))
        cipher = cur.fetchone()["pass_plain_encrypted"]
    assert cipher and plain not in cipher
    assert _decrypt_db_ciphertext(cipher) == plain

    app_id = STATE.get("appA")
    if app_id is None:
        created = _submit(http, user_a)
        assert created.status_code == 201, created.text
        app_id = created.json()["data"]["id"]
        STATE["appA"] = app_id
    assert http.post(
        f"/admin/pass-applications/{app_id}/approve",
        headers=user_b.headers,
        json={"pass_id": pass_id, "delivery_mode": "account"},
    ).status_code == 403
    assert http.post(
        f"/admin/pass-applications/{app_id}/approve",
        json={"pass_id": pass_id, "delivery_mode": "account"},
    ).status_code == 401

    # Unknown application / pass -> 404 (application stays pending).
    assert http.post(
        f"/admin/pass-applications/{uuid.uuid4()}/approve",
        headers=admin_user.headers,
        json={"pass_id": pass_id, "delivery_mode": "account"},
    ).status_code == 404
    unknown_pass = http.post(
        f"/admin/pass-applications/{app_id}/approve",
        headers=admin_user.headers,
        json={"pass_id": str(uuid.uuid4()), "delivery_mode": "account"},
    )
    assert unknown_pass.status_code == 404
    assert unknown_pass.json()["code"] == "PASS_NOT_FOUND"

    approved = http.post(
        f"/admin/pass-applications/{app_id}/approve",
        headers=admin_user.headers,
        json={"pass_id": pass_id, "delivery_mode": "account", "note": "account grant ok"},
    )
    assert approved.status_code == 200, approved.text
    grant = approved.json()["data"]
    assert plain not in approved.text
    assert "pass_plain" not in grant
    assert grant["delivery_mode"] == "account"
    assert grant["user_id"] == user_a.id
    assert grant["pass_id"] == pass_id
    assert grant["masked_pass"] == pass_created["masked_pass"]
    assert grant["status"] == "unclaimed"
    assert grant["emailed_at"] is None
    STATE["grantA"] = grant["id"]

    # Application becomes approved; cannot approve/reject again.
    mine = http.get("/pass-applications/me", headers=user_a.headers).json()["data"]["items"]
    app_row = next(item for item in mine if item["id"] == app_id)
    assert app_row["status"] == "approved"
    assert app_row["delivery_mode"] == "account"
    assert app_row["review_note"] == "account grant ok"
    again = http.post(
        f"/admin/pass-applications/{app_id}/approve",
        headers=admin_user.headers,
        json={"pass_id": pass_id, "delivery_mode": "account"},
    )
    assert again.status_code == 409
    assert again.json()["code"] == "PASS_APPLICATION_NOT_PENDING"
    reject_again = http.post(
        f"/admin/pass-applications/{app_id}/reject",
        headers=admin_user.headers,
        json={"reason": "late reject"},
    )
    assert reject_again.status_code == 409

    # Account grants: owner sees plaintext for account-mode unclaimed; other user gets nothing.
    grants_a = http.get("/account/pass-grants", headers=user_a.headers)
    assert grants_a.status_code == 200, grants_a.text
    mine_grant = next(g for g in grants_a.json()["data"]["items"] if g["id"] == grant["id"])
    assert mine_grant["pass_plain"] == plain
    summary_a = http.get("/account/summary", headers=user_a.headers).json()["data"]
    summary_grant = next(g for g in summary_a["granted_passes"] if g["id"] == grant["id"])
    assert summary_grant["pass_plain"] == plain
    grants_b = http.get("/account/pass-grants", headers=user_b.headers).json()["data"]["items"]
    assert all(g["id"] != grant["id"] for g in grants_b)
    summary_b = http.get("/account/summary", headers=user_b.headers).json()["data"]
    assert all(g["id"] != grant["id"] for g in summary_b["granted_passes"])

    # Encrypted grant storage + audit without plaintext.
    with db_cursor() as cur:
        cur.execute("SELECT pass_plain_encrypted FROM pass_grants WHERE id=%s", (grant["id"],))
        grant_cipher = cur.fetchone()["pass_plain_encrypted"]
    assert grant_cipher and plain not in grant_cipher
    assert _decrypt_db_ciphertext(grant_cipher) == plain
    audits = _audit_rows(app_id, "pass_application.approve")
    assert audits and all(plain not in json.dumps(row, default=str) for row in audits)
    assert audits[-1]["admin_user_id"] == admin_user.id

    # Owner redeems; plaintext disappears, status becomes claimed.
    redeem = http.post(
        "/passes/redeem",
        headers={**user_a.headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"pass_plain": plain},
    )
    assert redeem.status_code == 200, redeem.text
    after = http.get("/account/pass-grants", headers=user_a.headers).json()["data"]["items"]
    claimed = next(g for g in after if g["id"] == grant["id"])
    assert claimed["status"] == "claimed"
    assert claimed["pass_plain"] is None
    assert claimed["claimed_at"]


def test_email_mode_concurrent_approve_reject_and_audit(
    http, admin_user: E2eUser, user_a: E2eUser, user_b: E2eUser
) -> None:
    # New pending applications (user_a's previous app is approved; user_b has none).
    app_a2 = _submit(http, user_a)
    assert app_a2.status_code == 201, app_a2.text
    app_a2_id = app_a2.json()["data"]["id"]
    app_b1 = _submit(http, user_b)
    assert app_b1.status_code == 201, app_b1.text
    app_b1_id = app_b1.json()["data"]["id"]

    # Email-mode approve: success, no plaintext in response/grants, emailed_at set.
    email_pass = _create_pass(http, admin_user)
    email_plain = email_pass["pass_plain"]
    emailed = http.post(
        f"/admin/pass-applications/{app_a2_id}/approve",
        headers=admin_user.headers,
        json={"pass_id": email_pass["id"], "delivery_mode": "email", "note": "emailed"},
    )
    assert emailed.status_code == 200, emailed.text
    assert email_plain not in emailed.text
    email_grant = emailed.json()["data"]
    assert email_grant["delivery_mode"] == "email"
    assert email_grant["emailed_at"] is not None
    assert "pass_plain" not in email_grant
    grants_a = http.get("/account/pass-grants", headers=user_a.headers).json()["data"]["items"]
    email_card = next(g for g in grants_a if g["id"] == email_grant["id"])
    assert email_card["delivery_mode"] == "email"
    assert email_card["pass_plain"] is None
    assert email_card["status"] == "unclaimed"

    # Concurrent approve same application with two different passes -> only one succeeds.
    p1 = _create_pass(http, admin_user)
    p2 = _create_pass(http, admin_user)
    barrier = threading.Barrier(2)

    def approve_worker(pass_id: str):
        import httpx

        with httpx.Client(
            base_url=http.base_url, timeout=60.0, trust_env=False
        ) as client:
            barrier.wait(timeout=20)
            resp = client.post(
                f"/admin/pass-applications/{app_b1_id}/approve",
                headers=admin_user.headers,
                json={"pass_id": pass_id, "delivery_mode": "account"},
            )
            return resp.status_code, resp.json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(approve_worker, [p1["id"], p2["id"]]))
    codes = sorted(code for code, _ in results)
    assert codes == [200, 409], results
    assert all(code != 500 for code in codes)
    winner_body = next(body for code, body in results if code == 200)
    loser_body = next(body for code, body in results if code == 409)
    assert loser_body["code"] in {"PASS_APPLICATION_NOT_PENDING", "PASS_GRANT_UNAVAILABLE"}
    granted_b_pass = winner_body["data"]["pass_id"]
    ungranted_b_pass = p2["id"] if granted_b_pass == p1["id"] else p1["id"]
    with db_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM pass_grants WHERE application_id=%s", (app_b1_id,))
        assert cur.fetchone()["n"] == 1
        cur.execute("SELECT COUNT(*) AS n FROM pass_grants WHERE pass_id=%s", (granted_b_pass,))
        assert cur.fetchone()["n"] == 1

    # Approve with an already-granted pass -> 409 PASS_GRANT_UNAVAILABLE (app stays pending).
    app_c = _submit(http, user_a)
    assert app_c.status_code == 201, app_c.text
    app_c_id = app_c.json()["data"]["id"]
    reuse = http.post(
        f"/admin/pass-applications/{app_c_id}/approve",
        headers=admin_user.headers,
        json={"pass_id": granted_b_pass, "delivery_mode": "account"},
    )
    assert reuse.status_code == 409
    assert reuse.json()["code"] == "PASS_GRANT_UNAVAILABLE"

    # Reject requires non-empty reason; audit recorded; cannot reject twice.
    blank = http.post(
        f"/admin/pass-applications/{app_c_id}/reject",
        headers=admin_user.headers,
        json={"reason": "   "},
    )
    assert blank.status_code == 422
    rejected = http.post(
        f"/admin/pass-applications/{app_c_id}/reject",
        headers=admin_user.headers,
        json={"reason": "qualification not sufficient"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "rejected"
    assert rejected.json()["data"]["review_note"] == "qualification not sufficient"
    reject_audits = _audit_rows(app_c_id, "pass_application.reject")
    assert reject_audits and reject_audits[-1]["admin_user_id"] == admin_user.id
    reject_twice = http.post(
        f"/admin/pass-applications/{app_c_id}/reject",
        headers=admin_user.headers,
        json={"reason": "again"},
    )
    assert reject_twice.status_code == 409

    # Concurrent approve two different applications for the same unused pass -> one wins.
    app_d = _submit(http, user_a)
    assert app_d.status_code == 201, app_d.text
    app_d_id = app_d.json()["data"]["id"]
    app_e = _submit(http, user_b)
    assert app_e.status_code == 201, app_e.text
    app_e_id = app_e.json()["data"]["id"]
    shared_pass = _create_pass(http, admin_user)
    barrier2 = threading.Barrier(2)

    def approve_shared(app_id: str):
        import httpx

        with httpx.Client(base_url=http.base_url, timeout=60.0, trust_env=False) as client:
            barrier2.wait(timeout=20)
            resp = client.post(
                f"/admin/pass-applications/{app_id}/approve",
                headers=admin_user.headers,
                json={"pass_id": shared_pass["id"], "delivery_mode": "account"},
            )
            return resp.status_code, resp.json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results2 = list(pool.map(approve_shared, [app_d_id, app_e_id]))
    assert sorted(code for code, _ in results2) == [200, 409], results2
    assert all(code != 500 for code, _ in results2)
    with db_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM pass_grants WHERE pass_id=%s", (shared_pass["id"],))
        assert cur.fetchone()["n"] == 1
    loser_app = app_e_id if results2[0][0] == 200 else app_d_id
    loser_status = http.get("/pass-applications/me", headers=(user_b if loser_app == app_e_id else user_a).headers)
    loser_items = {i["id"]: i for i in loser_status.json()["data"]["items"]}
    assert loser_items[loser_app]["status"] == "pending"
