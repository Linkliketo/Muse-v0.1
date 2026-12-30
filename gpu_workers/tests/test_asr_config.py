from __future__ import annotations

from pathlib import Path

from services.asr.config import load_settings


def test_asr_port_is_not_derived_from_bridge_url(tmp_path: Path, monkeypatch) -> None:
    for key in ("CONSENT_ASR_PORT", "CONSENT_ASR_HOST", "MODEL_BRIDGE_BASE_URL", "BRIDGE_PORT", "BRIDGE_HOST"):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092\nBRIDGE_PORT=18092\n",
        encoding="utf-8",
    )
    settings = load_settings(env_file=env_file)
    assert settings.host == "127.0.0.1"
    assert settings.port == 18091


def test_asr_port_env_override(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CONSENT_ASR_PORT", "18191")
    monkeypatch.setenv("CONSENT_ASR_HOST", "0.0.0.0")
    env_file = tmp_path / ".env"
    env_file.write_text("MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092\n", encoding="utf-8")
    settings = load_settings(env_file=env_file)
    assert settings.host == "0.0.0.0"
    assert settings.port == 18191
