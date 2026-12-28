"""M5 E2E: email verification codes (HMAC/one-time/limits/anti-enumeration)
and password reset flow (revoke all refresh sessions).

Live backend on 127.0.0.1:8000 with EMAIL_SENDER=stub + Redis-C from root .env.
Codes are recovered in-memory via HMAC brute-force helper (no secrets printed).
"""
from __future__ import annotations

import uuid

import pytest

from conftest import (
    PASSWORD,
    recover_email_code,
    register_user,
    request_email_code,
)


@pytest.fixture(scope="module")
def m5_user(http):
    """Fresh user registered through the email-code flow (1 register call)."""
    return register_user(http, "m5auth")


def test_email_code_shape_cooldown_and_hmac_storage(http) -> None:
    email = f"pr-m5-cd-{uuid.uuid4().hex[:10]}@example.com"
    response = http.post("/auth/email-code", json={"email": email, "purpose": "register"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body["data"].keys()) == {"is_sent", "expires_in_seconds"}
    assert body["data"] == {"is_sent": True, "expires_in_seconds": 600}

    code, stored = recover_email_code(email, "register")
    assert len(code) == 4 and 1000 <= int(code) <= 9999
    assert len(stored) == 64 and stored != code
    # Response must not contain the code or any plaintext code field.
    assert code not in response.text

    # Same email + purpose within 60s cooldown -> 429 with Retry-After.
    again = http.post("/auth/email-code", json={"email": email, "purpose": "register"})
    assert again.status_code == 429, again.text
    assert again.json()["code"] == "AUTH_RATE_LIMITED"
    assert again.headers.get("retry-after")


def test_register_requires_code_and_flow_works(http, m5_user) -> None:
    # Missing email_code -> 422 validation error (no account creation).
    missing = http.post(
        "/auth/register",
        json={
            "email": f"pr-m5-nocode-{uuid.uuid4().hex[:8]}@example.com",
            "password": PASSWORD,
        },
    )
    assert missing.status_code == 422

    # Registered through code flow; login works with chosen password.
    login = http.post("/auth/login", json={"email": m5_user.email, "password": m5_user.password})
    assert login.status_code == 200, login.text
    assert login.json()["data"]["user"]["email"] == m5_user.email


def test_password_reset_flow_revokes_refresh_and_localizes_errors(http, m5_user) -> None:
    # Existing session refresh token to be revoked.
    login = http.post("/auth/login", json={"email": m5_user.email, "password": m5_user.password})
    assert login.status_code == 200, login.text
    old_refresh = login.json()["data"]["refresh_token"]
    old_password = m5_user.password
    new_password = "NewE2ePassw0rd789"

    # Request code (unified response).
    req = http.post("/auth/password-reset/request", json={"email": m5_user.email})
    assert req.status_code == 200, req.text
    assert req.json()["data"] == {"is_sent": True, "expires_in_seconds": 600}
    code, _ = recover_email_code(m5_user.email, "password_reset")
    assert code not in req.text

    # Weak new password rejected by validation (422) without consuming the code.
    weak = http.post(
        "/auth/password-reset/confirm",
        json={"email": m5_user.email, "code": code, "new_password": "weakpass"},
    )
    assert weak.status_code == 422

    # Wrong code -> AUTH_CODE_INVALID (does not consume the valid code).
    wrong_code = "0000" if code != "0000" else "0001"
    wrong = http.post(
        "/auth/password-reset/confirm",
        json={"email": m5_user.email, "code": wrong_code, "new_password": new_password},
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == "AUTH_CODE_INVALID"

    # Correct code -> reset succeeds.
    confirm = http.post(
        "/auth/password-reset/confirm",
        json={"email": m5_user.email, "code": code, "new_password": new_password},
    )
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["data"] == {"is_reset": True}

    # Old password fails, new password works.
    old_login = http.post("/auth/login", json={"email": m5_user.email, "password": old_password})
    assert old_login.status_code == 401
    assert old_login.json()["code"] == "AUTH_INVALID_CREDENTIALS"
    new_login = http.post("/auth/login", json={"email": m5_user.email, "password": new_password})
    assert new_login.status_code == 200, new_login.text

    # All refresh sessions of the account are revoked.
    refresh = http.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert refresh.status_code == 401
    assert refresh.json()["code"] in {"AUTH_TOKEN_INVALID", "AUTH_TOKEN_EXPIRED"}

    # Code is single-use: replay fails.
    replay = http.post(
        "/auth/password-reset/confirm",
        json={"email": m5_user.email, "code": code, "new_password": "AnotherPassw0rd999"},
    )
    assert replay.status_code == 400
    assert replay.json()["code"] in {"AUTH_CODE_EXPIRED", "AUTH_CODE_INVALID"}


def test_anti_enumeration_and_max_attempts(http, user_a) -> None:
    # Registered vs unregistered emails get identical response for reset request.
    unknown_email = f"pr-m5-unknown-{uuid.uuid4().hex[:10]}@example.com"
    known = http.post("/auth/password-reset/request", json={"email": user_a.email})
    unknown = http.post("/auth/password-reset/request", json={"email": unknown_email})
    assert known.status_code == unknown.status_code == 200
    assert known.json()["data"] == unknown.json()["data"] == {"is_sent": True, "expires_in_seconds": 600}

    # A code is stored for both (anti-enumeration: always attempt delivery).
    recover_email_code(unknown_email, "password_reset")

    # Wrong code responses are identical for known vs unknown email.
    w1 = http.post(
        "/auth/password-reset/confirm",
        json={"email": user_a.email, "code": "0000", "new_password": "E2eResetPass123"},
    )
    w2 = http.post(
        "/auth/password-reset/confirm",
        json={"email": unknown_email, "code": "0000", "new_password": "E2eResetPass123"},
    )
    assert w1.status_code == w2.status_code == 400
    assert w1.json()["code"] == w2.json()["code"] == "AUTH_CODE_INVALID"
    assert w1.json()["message"] == w2.json()["message"]

    # Max 5 failed verification attempts invalidate the code.
    attempt_email = f"pr-m5-attempt-{uuid.uuid4().hex[:10]}@example.com"
    request_email_code(http, attempt_email, "password_reset")
    code, _ = recover_email_code(attempt_email, "password_reset")
    wrong_candidates = [f"{i:04d}" for i in range(5) if f"{i:04d}" != code]
    assert len(wrong_candidates) == 5
    for wrong in wrong_candidates:
        resp = http.post(
            "/auth/password-reset/confirm",
            json={"email": attempt_email, "code": wrong, "new_password": "E2eResetPass123"},
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "AUTH_CODE_INVALID"
    after_max = http.post(
        "/auth/password-reset/confirm",
        json={"email": attempt_email, "code": code, "new_password": "E2eResetPass123"},
    )
    assert after_max.status_code == 400
    assert after_max.json()["code"] in {"AUTH_CODE_EXPIRED", "AUTH_CODE_INVALID"}
