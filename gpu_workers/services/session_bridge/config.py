"""Settings for the M2 session bridge (session_bridge).

Defaults use the current user's home directory (on the GPU host, $HOME/data is the shared
data symlink); override everything via environment variables in the launch script.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_HOME = Path.home()
DEFAULT_DATA = _HOME / "data" / "Muse"
DEFAULT_RUNTIME = DEFAULT_DATA / "runtime"


def _env(key: str, default: str = "") -> str:
    value = os.environ.get(key, "").strip()
    return value if value else default


def _env_bool(key: str, default: bool) -> bool:
    raw = _env(key, "").lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


@dataclass
class BridgeSettings:
    host: str = "127.0.0.1"
    port: int = 18091
    omni_base_url: str = "http://127.0.0.1:18090"
    omni_model_dir: Path = DEFAULT_DATA / "models" / "MiniCPM-o-4_5"
    flashhead_code_dir: Path = _HOME / "code" / "SoulX-FlashHead"
    flashhead_ckpt_dir: Path = DEFAULT_DATA / "models" / "SoulX-FlashHead"
    wav2vec_dir: Path = DEFAULT_DATA / "models" / "wav2vec2-base-960h"
    runtime_dir: Path = DEFAULT_RUNTIME
    omni_output_dir: Path | None = None
    max_upload_mb: int = 50
    max_turn_timeout: float = 300.0
    flashhead_enable_compile: bool = False
    flashhead_sampling_steps: int = 4
    flashhead_embed_bf16: bool = False
    flashhead_fast_path: bool = True
    flashhead_cudnn_benchmark: bool = False
    add_watermark: bool = True
    model_version: str = "SoulX-FlashHead-1_3B-Lite"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def resolved_omni_output_dir(self) -> Path:
        return self.omni_output_dir or (self.runtime_dir / "omni_out")

    @classmethod
    def from_env(cls) -> "BridgeSettings":
        runtime = Path(_env("RUNTIME_DIR", str(DEFAULT_RUNTIME)))
        return cls(
            host=_env("BRIDGE_HOST", "127.0.0.1"),
            port=int(_env("BRIDGE_PORT", "18091")),
            omni_base_url=_env("OMNI_BASE_URL", "http://127.0.0.1:18090"),
            omni_model_dir=Path(_env("MINICPMO_MODEL_DIR", str(DEFAULT_DATA / "models" / "MiniCPM-o-4_5"))),
            flashhead_code_dir=Path(_env("FLASHHEAD_CODE_DIR", str(_HOME / "code" / "SoulX-FlashHead"))),
            flashhead_ckpt_dir=Path(_env("SOULX_FLASHHEAD_DIR", str(DEFAULT_DATA / "models" / "SoulX-FlashHead"))),
            wav2vec_dir=Path(_env("FLASHHEAD_WAV2VEC_DIR", str(DEFAULT_DATA / "models" / "wav2vec2-base-960h"))),
            runtime_dir=runtime,
            omni_output_dir=Path(_env("OMNI_OUTPUT_DIR", str(runtime / "omni_out"))),
            max_upload_mb=int(_env("MAX_UPLOAD_SIZE_MB", "50")),
            max_turn_timeout=float(_env("M2_TURN_TIMEOUT_SECONDS", "300")),
            flashhead_enable_compile=_env_bool("FLASHHEAD_ENABLE_COMPILE", False),
            flashhead_sampling_steps=int(_env("FLASHHEAD_SAMPLING_STEPS", "4")),
            flashhead_embed_bf16=_env_bool("FLASHHEAD_EMBED_BF16", False),
            flashhead_fast_path=_env_bool("FLASHHEAD_FAST_PATH", True),
            flashhead_cudnn_benchmark=_env_bool("FLASHHEAD_CUDNN_BENCHMARK", False),
            add_watermark=_env_bool("FLASHHEAD_ADD_WATERMARK", True),
            model_version=_env("FLASHHEAD_MODEL_VERSION", "SoulX-FlashHead-1_3B-Lite"),
        )
