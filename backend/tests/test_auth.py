"""Auth endpoint tests: register / login / refresh / me / ownership."""

from __future__ import annotations

import httpx
import pytest

from tests.helpers import clear_email_cooldown, register_user, request_email_code


async def test_register_login_refresh_and_me(api_client: httpx.AsyncClient) -> None:
    _, code = await request_email_code(api_client, "Alice@Example.com", "register")
    response = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice@Example.com",
            "password": "Passw0rd123",
            "email_code": code,
            "nickname": "Alice",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["code"] == "OK"
    data = body["data"]
    assert data["token_type"] == "bearer"
    assert data["access_token_expires_in_seconds"] > 0
    assert data["refresh_token_expires_in_seconds"] > 0
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["role"] == "user"
    assert data["user"]["status"] == "active"
    assert data["user"]["nickname"] == "Alice"

    # Duplicate email (case-insensitive) -> 409 AUTH_EMAIL_TAKEN
    await clear_email_cooldown(api_client, "alice@example.com")
    _, dup_code = await request_email_code(api_client, "alice@example.com", "register")
    duplicate = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "password": "Passw0rd123",
            "email_code": dup_code,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "AUTH_EMAIL_TAKEN"

    # Wrong password -> 401 AUTH_INVALID_CREDENTIALS
    wrong = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPass123"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "AUTH_INVALID_CREDENTIALS"

    # Login succeeds
    login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "Passw0rd123"},
    )
    assert login.status_code == 200
    tokens = login.json()["data"]

    # /me requires access token
    no_auth = await api_client.get("/api/v1/me")
    assert no_auth.status_code == 401
    assert no_auth.json()["code"] == "AUTH_REQUIRED"

    me = await api_client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert me.status_code == 200
    assert me.json()["data"]["email"] == "alice@example.com"

    # Refresh token cannot be used as an access token
    misuse = await api_client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert misuse.status_code == 401
    assert misuse.json()["code"] == "AUTH_TOKEN_INVALID"

    # Refresh rotates the token pair and revokes the old refresh session
    refreshed = await api_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()["data"]
    assert new_tokens["refresh_token"] != tokens["refresh_token"]
    assert new_tokens["access_token"]

    reuse = await api_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reuse.status_code == 401
    assert reuse.json()["code"] == "AUTH_TOKEN_INVALID"

    me2 = await api_client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {new_tokens['access_token']}"}
    )
    assert me2.status_code == 200


@pytest.mark.parametrize(
    "password",
    ["short1", "alllettersonly", "1234567890", "a1"],
)
async def test_register_rejects_weak_passwords(api_client: httpx.AsyncClient, password: str) -> None:
    response = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "weak@example.com", "password": password, "email_code": "1234"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


async def test_invalid_token_is_rejected(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get(
        "/api/v1/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_TOKEN_INVALID"

    gibberish_refresh = await api_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": "not-a-jwt"}
    )
    assert gibberish_refresh.status_code == 401
    assert gibberish_refresh.json()["code"] == "AUTH_TOKEN_INVALID"


async def test_register_requires_valid_email(api_client: httpx.AsyncClient) -> None:
    response = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "Passw0rd123", "email_code": "1234"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


async def test_registered_user_can_access_profile_endpoints(api_client: httpx.AsyncClient) -> None:
    headers, data = await register_user(api_client, email="bob@example.com")
    assert data["user"]["email"] == "bob@example.com"
    listed = await api_client.get("/api/v1/persona-profiles", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["data"]["items"] == []
