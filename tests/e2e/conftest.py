"""Shared fixtures for Muse-PR cross-module E2E tests (live backend).

Run (backend venv has httpx/pytest/pymysql):
    backend/.venv/Scripts/python.exe -m pytest tests/e2e -q -o addopts=""

Target (env overridable):
    MUSE_E2E_BASE_URL   default http://127.0.0.1:8000
    MUSE_E2E_ASR_URL    default http://127.0.0.1:18091 (consent ASR readiness check)
    MUSE_E2E_ADMIN_EMAIL / MUSE_E2E_ADMIN_PASSWORD
        admin credentials for /api/v1/admin/* tests; falls back to repo root .env
        BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD (never printed / committed).
    MUSE_E2E_DATABASE_URL
        optional read/write test verification DSN; falls back to repo root .env
        BACKEND_DATABASE_URL (only used for test users' rows, audit_logs checks and
        quota/expiry fixtures; never printed).

These tests never modify `article/` or business source; uploads go through the
backend API only (stored outside the repo by STORAGE_ROOT/UPLOAD_DIR).
"""
from __future__ import annotations

import base64
import contextlib
import os
import struct
import subprocess
import tempfile
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT_ENV_PATH = REPO_ROOT / ".env"
BASE_URL = os.environ.get("MUSE_E2E_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
API = BASE_URL + "/api/v1"
ASR_URL = os.environ.get("MUSE_E2E_ASR_URL", "http://127.0.0.1:18091").rstrip("/")

# 1x1 transparent PNG
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PASSWORD = "E2ePassw0rd123"


def load_root_env() -> dict[str, str]:
    """Parse repo-root .env as UTF-8 (values stay in memory; never printed)."""
    values: dict[str, str] = {}
    if not ROOT_ENV_PATH.is_file():
        return values
    for raw_line in ROOT_ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def silent_wav_bytes() -> bytes:
    """Minimal 16 kHz mono 16-bit WAV header + 20 ms of silence (for upload checks)."""
    samples = b"\x00\x00" * 320
    data_size = len(samples)
    return (
        b"RIFF"
        + struct.pack("<I", 36 + data_size)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
        + b"data"
        + struct.pack("<I", data_size)
        + samples
    )


def synthesize_chinese_wav(text: str, out_path: Path) -> bool:
    """Generate a WAV reading `text` with Windows SAPI (Huihui/Yaoyao/Kangkang).

    Returns True on success; tests using this helper skip when no Chinese SAPI
    voice / PowerShell is available (e.g. non-Windows CI).
    """
    if os.name != "nt":
        return False
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$v = $s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name } | "
        "Where-Object { $_ -match 'Huihui|Yaoyao|Kangkang' } | Select-Object -First 1; "
        "if (-not $v) { exit 3 }; "
        "$s.SelectVoice($v); "
        f"$t = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')); "
        f"$s.SetOutputToWaveFile('{str(out_path)}'); $s.Speak($t); $s.Dispose()"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 1000


@dataclass
class E2eUser:
    email: str
    password: str
    token: str
    id: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


@pytest.fixture(scope="session")
def http() -> httpx.Client:
    with httpx.Client(base_url=API, timeout=60.0, trust_env=False) as client:
        yield client


def recover_email_code(email: str, purpose: str) -> tuple[str, str]:
    """Recover the 4-digit code in-memory from Redis HMAC hash (stub-mode e2e helper).

    Reads repo-root .env REDIS_C_URL / JWT_SECRET_KEY; never prints the code or
    secret. Verifies the stored value is a 64-hex HMAC (no plaintext 4-digit code).
    """
    try:
        import hashlib
        import hmac
        import redis
    except ImportError:  # pragma: no cover
        pytest.skip("redis package not available in test interpreter (use backend/.venv)")
    env = load_root_env()
    raw_url = env.get("REDIS_C_URL") or ""
    secret = env.get("JWT_SECRET_KEY") or ""
    if not raw_url or not secret:
        pytest.skip("REDIS_C_URL/JWT_SECRET_KEY not available for email-code e2e helper")
    url = raw_url.replace("rediss://", "redis://", 1)
    parts = urllib.parse.urlsplit(url)
    db_index = int((parts.path or "/0").lstrip("/") or "0")
    client = redis.Redis(
        host=parts.hostname or "127.0.0.1",
        port=parts.port or 6379,
        password=urllib.parse.unquote(parts.password or None) if parts.password else None,
        db=db_index,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )
    normalized = email.strip().lower()
    stored = client.get(f"email_code:code:{purpose}:{normalized}")
    if stored is None:
        pytest.fail(f"no verification code stored in Redis for purpose={purpose}")
    if not (isinstance(stored, str) and len(stored) == 64 and all(c in "0123456789abcdef" for c in stored)):
        pytest.fail("stored verification code must be a 64-hex HMAC hash, never plaintext")
    message_prefix = f"{purpose}:{normalized}:"
    for candidate in range(1000, 10000):
        digest = hmac.new(
            secret.encode("utf-8"),
            (message_prefix + str(candidate)).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if hmac.compare_digest(stored, digest):
            return str(candidate), stored
    pytest.fail("could not match stored HMAC against 1000-9999 candidates")


def request_email_code(client: httpx.Client, email: str, purpose: str) -> dict:
    response = client.post("/auth/email-code", json={"email": email, "purpose": purpose})
    if response.status_code == 429:
        pytest.skip("email-code rate limit reached; wait a minute and rerun")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == "OK"
    return body["data"]


def register_user(client: httpx.Client, tag: str, password: str = PASSWORD) -> E2eUser:
    email = f"pr-e2e-{uuid.uuid4().hex[:12]}-{tag}@example.com"
    request_email_code(client, email, "register")
    code, _ = recover_email_code(email, "register")
    response = client.post(
        "/auth/register",
        json={
            "email": email,
            "password": password,
            "nickname": f"e2e-{tag}",
            "email_code": code,
        },
    )
    if response.status_code == 429:
        pytest.skip("register rate limit reached for this IP; wait a minute and rerun")
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["token_type"] == "bearer"
    assert data["access_token_expires_in_seconds"] > 0
    assert data["refresh_token_expires_in_seconds"] > 0
    return E2eUser(email=email, password=password, token=data["access_token"], id=data["user"]["id"])


@pytest.fixture(scope="session")
def user_a(http: httpx.Client) -> E2eUser:
    return register_user(http, "a")


@pytest.fixture(scope="session")
def user_b(http: httpx.Client) -> E2eUser:
    return register_user(http, "b")


@pytest.fixture(scope="session")
def admin_user(http: httpx.Client) -> E2eUser:
    env = load_root_env()
    email = (
        os.environ.get("MUSE_E2E_ADMIN_EMAIL")
        or env.get("BOOTSTRAP_ADMIN_EMAIL")
        or ""
    ).strip()
    password = (
        os.environ.get("MUSE_E2E_ADMIN_PASSWORD")
        or env.get("BOOTSTRAP_ADMIN_PASSWORD")
        or ""
    )
    if not email or not password:
        pytest.skip("admin credentials not provided (MUSE_E2E_ADMIN_* or root .env BOOTSTRAP_ADMIN_*)")
    response = http.post("/auth/login", json={"email": email, "password": password})
    if response.status_code == 429:
        pytest.skip("login rate limit reached for admin account; wait a minute and rerun")
    if response.status_code != 200:
        pytest.skip(f"admin login failed with HTTP {response.status_code}")
    data = response.json()["data"]
    assert data["user"]["role"] == "admin"
    return E2eUser(
        email=data["user"]["email"],
        password=password,
        token=data["access_token"],
        id=data["user"]["id"],
    )


@contextlib.contextmanager
def db_cursor() -> Iterator[object]:
    """Best-effort DB cursor for e2e verification fixtures (test-scoped rows only).

    Requires pymysql (present in backend venv as aiomysql dependency) and a DSN
    from MUSE_E2E_DATABASE_URL or repo root .env BACKEND_DATABASE_URL.
    """
    try:
        import pymysql
        import pymysql.cursors
    except ImportError:  # pragma: no cover
        pytest.skip("pymysql not available in test interpreter (use backend/.venv)")
    env = load_root_env()
    raw_url = os.environ.get("MUSE_E2E_DATABASE_URL") or env.get("BACKEND_DATABASE_URL") or ""
    if not raw_url:
        pytest.skip("no database DSN available for e2e DB verification")
    url = raw_url.replace("mysql+aiomysql://", "mysql://", 1).replace("mysql+asyncmy://", "mysql://", 1)
    parts = urllib.parse.urlsplit(url)
    params = dict(
        host=parts.hostname or "127.0.0.1",
        port=parts.port or 3306,
        user=urllib.parse.unquote(parts.username or ""),
        password=urllib.parse.unquote(parts.password or ""),
        database=parts.path.lstrip("/"),
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=10,
    )
    conn = pymysql.connect(**params)
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            yield cursor
    finally:
        conn.close()


def require_session_created_or_skip(response: httpx.Response) -> dict:
    """M2: POST /sessions now calls the model bridge; 503 MODEL_UNAVAILABLE is
    the contract's graceful degradation when the bridge is not deployed/ready.
    Skip session-dependent live assertions in that case (backend unit tests
    cover the bridge chain with a fake bridge)."""
    if response.status_code == 503:
        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        if body.get("code") == "MODEL_UNAVAILABLE":
            pytest.skip("model bridge not ready (503 MODEL_UNAVAILABLE); live session e2e requires bridge")
    return response.json()["data"]


def create_profile(client: httpx.Client, user: E2eUser, name: str = "E2E 底档") -> dict:
    response = client.post(
        "/persona-profiles",
        headers=user.headers,
        data={"name": name},
        files={
            "portrait_file": ("portrait.png", PNG_BYTES, "image/png"),
            "ref_audio_file": ("ref.wav", silent_wav_bytes(), "audio/wav"),
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["code"] == "OK"
    return body["data"]


def make_verified_profile(client: httpx.Client, user: E2eUser, name: str = "E2E 已授权底档") -> dict:
    """Create a persona profile and verify consent through the live ASR service.

    Prefers the challenge template that round-trips reliably through
    SAPI -> faster-whisper; retries up to 3 verifications on borderline ASR.
    """
    asr = httpx.get(f"{ASR_URL}/health/ready", timeout=5, trust_env=False)
    if asr.status_code != 200:
        pytest.skip("consent ASR service on 18091 is not ready")

    profile = create_profile(client, user, name=name)
    profile_id = profile["id"]
    last_error = None
    verify_attempts = 0
    for _ in range(20):
        start = client.post(
            f"/persona-profiles/{profile_id}/voice-consent/start", headers=user.headers
        )
        if start.status_code == 429:
            pytest.skip("consent start rate limit reached; wait a minute and rerun")
        assert start.status_code == 200, start.text
        challenge = start.json()["data"]
        challenge_id = challenge["challenge_id"]
        challenge_text = challenge["challenge_text"]
        if not challenge_text.startswith("我确认授权"):
            continue
        verify_attempts += 1
        with tempfile.TemporaryDirectory(prefix="muse_e2e_") as tmp:
            wav_path = Path(tmp) / "challenge.wav"
            if not synthesize_chinese_wav(challenge_text, wav_path):
                pytest.skip("no Windows Chinese SAPI voice available for consent TTS")
            verify = client.post(
                f"/persona-profiles/{profile_id}/voice-consent/verify",
                headers=user.headers,
                data={"challenge_id": challenge_id},
                files={"audio_file": ("challenge.wav", wav_path.read_bytes(), "audio/wav")},
            )
        if verify.status_code == 200:
            data = verify.json()["data"]
            assert data["is_voice_consent_verified"] is True
            assert data["match_score"] >= 0.80
            return {"profile": profile, "challenge_id": challenge_id, "verify": data}
        last_error = verify.text
        if verify_attempts >= 3:
            break
    pytest.fail(f"consent verification did not pass with live ASR: {last_error}")


@pytest.fixture(scope="session")
def verified_profile(http: httpx.Client, user_a: E2eUser) -> dict:
    """M1 verified profile for user A (deleted at end of M1 delete test)."""
    return make_verified_profile(http, user_a, name="E2E 已授权底档")


@pytest.fixture(scope="session")
def m4_verified_profile(http: httpx.Client, user_a: E2eUser) -> dict:
    """M4 verified profile for user A (separate from the M1 fixture, which gets deleted)."""
    return make_verified_profile(http, user_a, name="M4 联调底档")
