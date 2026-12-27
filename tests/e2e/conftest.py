"""Shared fixtures for Muse-PR cross-module E2E tests (live backend).

Run (backend venv has httpx/pytest):
    backend/.venv/Scripts/python.exe -m pytest tests/e2e -q

Target (env overridable):
    MUSE_E2E_BASE_URL   default http://127.0.0.1:8000
    MUSE_E2E_ASR_URL    default http://127.0.0.1:18091 (consent ASR readiness check)

These tests never modify `article/` or business source; uploads go through the
backend API only (stored outside the repo by STORAGE_ROOT/UPLOAD_DIR).
"""
from __future__ import annotations

import base64
import os
import struct
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("MUSE_E2E_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
API = BASE_URL + "/api/v1"
ASR_URL = os.environ.get("MUSE_E2E_ASR_URL", "http://127.0.0.1:18091").rstrip("/")

# 1x1 transparent PNG
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PASSWORD = "E2ePassw0rd123"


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


def _register(client: httpx.Client, tag: str) -> E2eUser:
    email = f"pr-e2e-{uuid.uuid4().hex[:12]}-{tag}@example.com"
    response = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD, "nickname": f"e2e-{tag}"},
    )
    if response.status_code == 429:
        pytest.skip("register rate limit reached for this IP; wait a minute and rerun")
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["token_type"] == "bearer"
    assert data["access_token_expires_in_seconds"] > 0
    assert data["refresh_token_expires_in_seconds"] > 0
    return E2eUser(email=email, password=PASSWORD, token=data["access_token"], id=data["user"]["id"])


@pytest.fixture(scope="session")
def user_a(http: httpx.Client) -> E2eUser:
    return _register(http, "a")


@pytest.fixture(scope="session")
def user_b(http: httpx.Client) -> E2eUser:
    return _register(http, "b")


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


@pytest.fixture(scope="session")
def verified_profile(http: httpx.Client, user_a: E2eUser) -> dict:
    """Create a persona profile for user A and verify consent through live ASR.

    The challenge phrase is chosen from the template that round-trips reliably
    through SAPI -> faster-whisper; retries up to 3 challenges if ASR similarity
    is borderline (real ASR is non-deterministic).
    """
    asr = httpx.get(f"{ASR_URL}/health/ready", timeout=5, trust_env=False)
    if asr.status_code != 200:
        pytest.skip("consent ASR service on 18091 is not ready")

    profile = create_profile(http, user_a, name="E2E 已授权底档")
    profile_id = profile["id"]
    last_error = None
    verify_attempts = 0
    for _ in range(20):
        start = http.post(
            f"/persona-profiles/{profile_id}/voice-consent/start", headers=user_a.headers
        )
        assert start.status_code == 200, start.text
        challenge = start.json()["data"]
        challenge_id = challenge["challenge_id"]
        challenge_text = challenge["challenge_text"]
        if not challenge_text.startswith("我确认授权"):
            # Prefer the template with the best ASR recognition margin.
            continue
        verify_attempts += 1
        with tempfile.TemporaryDirectory(prefix="muse_e2e_") as tmp:
            wav_path = Path(tmp) / "challenge.wav"
            if not synthesize_chinese_wav(challenge_text, wav_path):
                pytest.skip("no Windows Chinese SAPI voice available for consent TTS")
            verify = http.post(
                f"/persona-profiles/{profile_id}/voice-consent/verify",
                headers=user_a.headers,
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
