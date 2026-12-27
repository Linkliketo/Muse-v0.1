from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

GPU_WORKERS_DIR = Path(__file__).resolve().parents[1]
if str(GPU_WORKERS_DIR) not in sys.path:
    sys.path.insert(0, str(GPU_WORKERS_DIR))

from services.asr.app import create_app  # noqa: E402
from services.asr.config import AsrSettings  # noqa: E402
from services.asr.text_match import evaluate_consent  # noqa: E402

CHALLENGE = "我同意使用我的声音进行科研预览，授权编号是 4827。"


class FakeEngine:
    def __init__(self, transcript: str = "我同意使用我的声音进行科研预览，授权编号是4827。"):
        self.ready = False
        self.error = None
        self.loaded_at = None
        self.transcript = transcript
        self.calls = 0

    def load(self) -> None:
        self.ready = True
        self.loaded_at = "2026-12-27T00:00:00+00:00"

    def status(self) -> dict:
        return {
            "service": "consent-asr",
            "ready": self.ready,
            "status": "ready" if self.ready else "loading",
            "asr_backend": "faster-whisper",
            "asr_model": "small",
            "asr_version": "fake",
            "model_dir": "D:/Sentiluna/models/faster-whisper-small",
            "device": "cpu",
            "compute_type": "int8",
            "language_default": "zh",
            "loaded_at": self.loaded_at,
        }

    def verify(self, audio_bytes, challenge_text, filename=None, language=None, threshold=None):
        self.calls += 1
        if audio_bytes == b"NOT_AUDIO":
            from services.asr.engine import AudioDecodeError

            raise AudioDecodeError("failed to decode audio")
        used_language = language or "zh"
        ev = evaluate_consent(challenge_text, self.transcript, 0.80 if threshold is None else threshold)
        return {
            "transcript": self.transcript,
            "similarity": ev["similarity"],
            "matched": ev["matched"],
            "threshold": ev["threshold"],
            "digits_expected": ev["digits_expected"],
            "digits_found": ev["digits_found"],
            "model": "faster-whisper-small",
            "language": used_language,
            "duration_ms": 1200,
            "latency_ms": 5,
        }


def _wait_ready(client: TestClient, timeout: float = 2.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        resp = client.get("/health/ready")
        last = resp
        if resp.status_code == 200:
            return resp.json()
        time.sleep(0.02)
    raise AssertionError(f"service not ready, last={last.status_code if last else None} {last.text if last else ''}")


def test_health_503_until_loaded_then_200() -> None:
    engine = FakeEngine()
    app = create_app(settings=AsrSettings(), engine=engine, auto_load=False)
    with TestClient(app) as client:
        resp = client.get("/health/ready")
        assert resp.status_code == 503
        body = resp.json()
        assert body["ready"] is False
        assert body["status"] == "loading"

        engine.load()
        resp = client.get("/health/ready")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ready"] is True
        assert body["asr_model"] == "small"
        assert body["asr_backend"] == "faster-whisper"


def test_background_load_reaches_ready() -> None:
    app = create_app(settings=AsrSettings(), engine=FakeEngine(), auto_load=True)
    with TestClient(app) as client:
        body = _wait_ready(client)
        assert body["status"] == "ready"


def test_verify_consent_multipart_ok() -> None:
    engine = FakeEngine()
    app = create_app(settings=AsrSettings(), engine=engine, auto_load=False)
    engine.load()
    with TestClient(app) as client:
        resp = client.post(
            "/v1/verify-consent",
            data={"challenge_text": CHALLENGE},
            files={"audio": ("consent.wav", b"FAKE_WAV_BYTES", "audio/wav")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["matched"] is True
        assert body["transcript"].endswith("4827。")
        assert body["similarity"] == 1.0
        assert body["digits_expected"] == "4827"
        assert body["digits_found"] == "4827"
        assert body["challenge_text"] == CHALLENGE
        assert body["model"] == "faster-whisper-small"
        assert body["language"] == "zh"


def test_verify_consent_json_base64_wrong_digits() -> None:
    engine = FakeEngine("我同意使用我的声音进行科研预览，授权编号是9153。")
    app = create_app(settings=AsrSettings(), engine=engine, auto_load=False)
    engine.load()
    payload = {
        "audio_base64": base64.b64encode(b"FAKE_AUDIO").decode("ascii"),
        "challenge_text": CHALLENGE,
        "language": "zh",
    }
    with TestClient(app) as client:
        resp = client.post("/v1/verify-consent", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert body["matched"] is False
        assert body["digits_found"] == "9153"


def test_verify_consent_empty_transcript_returns_200_not_matched() -> None:
    engine = FakeEngine("")
    app = create_app(settings=AsrSettings(), engine=engine, auto_load=False)
    engine.load()
    with TestClient(app) as client:
        resp = client.post(
            "/v1/verify-consent",
            data={"challenge_text": CHALLENGE},
            files={"audio": ("silence.wav", b"FAKE_SILENCE", "audio/wav")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["transcript"] == ""
        assert body["matched"] is False
        assert body["similarity"] == 0.0
        assert body["digits_found"] == ""


def test_verify_consent_validation_errors() -> None:
    engine = FakeEngine()
    app = create_app(settings=AsrSettings(max_audio_mb=1), engine=engine, auto_load=False)
    engine.load()
    with TestClient(app) as client:
        resp = client.post(
            "/v1/verify-consent",
            data={"challenge_text": CHALLENGE},
            files={"audio": ("bad.wav", b"NOT_AUDIO", "audio/wav")},
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "VALIDATION_ERROR"
        assert "message" in resp.json()

        resp = client.post(
            "/v1/verify-consent",
            data={"challenge_text": ""},
            files={"audio": ("a.wav", b"OK", "audio/wav")},
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "VALIDATION_ERROR"

        resp = client.post(
            "/v1/verify-consent",
            json={"audio_base64": "%%%not-base64%%%", "challenge_text": CHALLENGE},
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "VALIDATION_ERROR"

        resp = client.post(
            "/v1/verify-consent",
            data={"challenge_text": CHALLENGE},
            files={"audio": ("big.wav", b"x" * (1024 * 1024 + 1), "audio/wav")},
        )
        assert resp.status_code == 413
        assert resp.json()["code"] == "FILE_TOO_LARGE"

        resp = client.post("/v1/verify-consent", content=b"plain text", headers={"content-type": "text/plain"})
        assert resp.status_code == 400
        assert resp.json()["code"] == "VALIDATION_ERROR"


def test_verify_consent_503_when_not_ready() -> None:
    app = create_app(settings=AsrSettings(), engine=FakeEngine(), auto_load=False)
    with TestClient(app) as client:
        resp = client.post(
            "/v1/verify-consent",
            data={"challenge_text": CHALLENGE},
            files={"audio": ("a.wav", b"OK", "audio/wav")},
        )
        assert resp.status_code == 503
        assert resp.json()["code"] == "MODEL_UNAVAILABLE"
