"""Configuration loading for the M1 consent ASR service.

Priority: explicit CLI/function args > process environment > root .env > defaults.
Never logs or returns secrets.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

GPU_WORKERS_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = GPU_WORKERS_DIR.parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env"
DEFAULT_MODELS_ROOT = Path("D:/Sentiluna/models")


def load_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file as UTF-8 without overriding os.environ."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def _get(env_file_values: dict[str, str], key: str, default: str = "") -> str:
    if key in os.environ and os.environ[key] != "":
        return os.environ[key]
    return env_file_values.get(key, default)


@dataclass
class AsrSettings:
    host: str = "127.0.0.1"
    port: int = 18091
    model_name: str = "small"
    model_dir: Path = DEFAULT_MODELS_ROOT / "faster-whisper-small"
    device: str = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = 8
    language: str = "zh"
    initial_prompt: str = "以下是普通话朗读的授权句，包含四位数字。"
    vad_filter: bool = True
    match_threshold: float = 0.80
    max_audio_mb: int = 50

    @property
    def max_audio_bytes(self) -> int:
        return self.max_audio_mb * 1024 * 1024


def _parse_port_from_base_url(url: str) -> int | None:
    if not url:
        return None
    try:
        parsed = urlparse(url if "://" in url else f"http://{url}")
        return parsed.port
    except ValueError:
        return None


def load_settings(env_file: Path | None = DEFAULT_ENV_FILE) -> AsrSettings:
    values = load_env_file(env_file or DEFAULT_ENV_FILE)

    model_name = _get(values, "CONSENT_ASR_MODEL", "small").strip() or "small"

    model_dir_env = _get(values, "CONSENT_ASR_MODEL_DIR", "").strip()
    if model_dir_env:
        model_dir = Path(model_dir_env)
    else:
        models_root_env = _get(values, "MUSE_MODELS_ROOT", "").strip()
        models_root = Path(models_root_env) if models_root_env else DEFAULT_MODELS_ROOT
        model_dir = models_root / f"faster-whisper-{model_name}"

    port_env = _get(values, "CONSENT_ASR_PORT", "").strip()
    if port_env.isdigit():
        port = int(port_env)
    else:
        bridge_port = _get(values, "BRIDGE_PORT", "").strip()
        if bridge_port.isdigit():
            port = int(bridge_port)
        else:
            port = (
                _parse_port_from_base_url(bridge_port)
                or _parse_port_from_base_url(_get(values, "MODEL_BRIDGE_BASE_URL", ""))
                or 18091
            )

    host = _get(values, "CONSENT_ASR_HOST", "").strip() or _get(values, "BRIDGE_HOST", "127.0.0.1").strip() or "127.0.0.1"

    def _int(key: str, default: int) -> int:
        raw = _get(values, key, "").strip()
        try:
            return int(raw) if raw else default
        except ValueError:
            return default

    def _float(key: str, default: float) -> float:
        raw = _get(values, key, "").strip()
        try:
            return float(raw) if raw else default
        except ValueError:
            return default

    def _bool(key: str, default: bool) -> bool:
        raw = _get(values, key, "").strip().lower()
        if not raw:
            return default
        return raw in {"1", "true", "yes", "on"}

    return AsrSettings(
        host=host,
        port=port,
        model_name=model_name,
        model_dir=model_dir,
        device=_get(values, "CONSENT_ASR_DEVICE", "cpu").strip() or "cpu",
        compute_type=_get(values, "CONSENT_ASR_COMPUTE_TYPE", "int8").strip() or "int8",
        cpu_threads=_int("CONSENT_ASR_CPU_THREADS", 8),
        language=_get(values, "CONSENT_ASR_LANGUAGE", "zh").strip() or "zh",
        initial_prompt=_get(
            values,
            "CONSENT_ASR_INITIAL_PROMPT",
            "以下是普通话朗读的授权句，包含四位数字。",
        ),
        vad_filter=_bool("CONSENT_ASR_VAD_FILTER", True),
        match_threshold=_float("CONSENT_MATCH_THRESHOLD", 0.80),
        max_audio_mb=_int("CONSENT_ASR_MAX_AUDIO_MB", 50),
    )
