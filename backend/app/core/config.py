"""Application settings loaded from environment variables and .env files.

Secrets are only ever read from the environment / local .env, never hardcoded.
File paths are handled with pathlib and all files are read as UTF-8.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Runtime ---
    muse_env: str = "development"
    app_name: str = "muse-backend"
    app_version: str = "0.1.0"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    backend_cors_origins: str = "http://127.0.0.1:5173"

    # --- MySQL (user server: 5.7.44; SQLAlchemy 2.0 async + aiomysql, utf8mb4) ---
    # Real connection info comes from .env (BACKEND_DATABASE_URL); never hardcode secrets.
    backend_database_url: str = (
        "mysql+aiomysql://muse@127.0.0.1:3306/muse?charset=utf8mb4"
    )
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_timeout_seconds: float = 5.0

    # --- Redis-Q (queue/locks, 6380) and Redis-C (cache/pubsub, 6381) ---
    redis_q_url: str = "redis://127.0.0.1:6380/0"
    redis_c_url: str = "redis://127.0.0.1:6381/0"

    # --- Health checks ---
    health_check_timeout_ms: int = 1500

    # --- Rate limiting (Redis-C fixed window; disabled in unit tests via env/settings) ---
    rate_limit_enabled: bool = True
    login_ip_limit_per_minute: int = 10
    login_account_limit_per_minute: int = 5
    register_ip_limit_per_minute: int = 10
    consent_start_limit_per_minute: int = 10
    consent_verify_limit_per_minute: int = 10
    trusted_proxy_ips: str = ""

    # --- Voice consent challenges ---
    voice_consent_ttl_seconds: int = 600
    voice_consent_max_attempts: int = 5
    consent_asr_timeout_seconds: float = 30.0

    # --- Bootstrap admin (created at startup if missing; never logged) ---
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""

    # --- M5: email / SMTP (secrets only from env; never logged or committed) ---
    email_sender: str = "stub"  # stub | smtp
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = 465
    smtp_use_ssl: bool = True
    smtp_username: str = ""
    smtp_auth_code: str = ""
    smtp_from: str = ""
    smtp_from_name: str = "Sentiluna Muse"
    smtp_timeout_seconds: float = 10.0
    email_code_ttl_seconds: int = 600
    email_code_max_attempts: int = 5
    email_code_send_cooldown_seconds: int = 60
    email_code_hourly_limit: int = 5
    email_code_ip_limit_per_hour: int = 20
    pass_encryption_key: str = ""

    # --- M4: passes / series subscribe / public links ---
    public_web_base_url: str = "https://sentiluna.linkling.cn"
    pass_rate_limit_per_minute: int = 5
    pass_failure_lock_threshold: int = 10
    pass_failure_lock_seconds: int = 1800
    subscribe_ip_limit_per_minute: int = 20

    # --- Auth (used from M1 onwards) ---
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expire_days: int = 7

    # --- Storage (outside repo in production; always set via .env/env vars) ---
    # Defaults are intentionally relative/cross-platform; no local absolute paths.
    storage_root: Path = Path("data")
    upload_dir: Path = Path("data/uploads")
    output_dir: Path = Path("data/outputs")
    max_upload_size_mb: int = 50

    # --- Model services (Muse-model owns; backend is the only caller) ---
    model_omni_base_url: str = "http://127.0.0.1:18090"
    model_asr_base_url: str = ""  # defaults to model_bridge_base_url when empty
    model_bridge_base_url: str = "http://127.0.0.1:18091"
    model_http_timeout_seconds: float = 30.0
    model_connect_timeout_seconds: float = 5.0
    model_session_timeout_seconds: float = 90.0
    model_turn_timeout_seconds: float = 180.0
    realtime_start_timeout_seconds: float = 10.0
    realtime_ready_timeout_seconds: float = 15.0

    # --- Voice consent ASR (M1) ---
    consent_asr_backend: str = "faster-whisper"
    consent_asr_model: str = "small"
    consent_match_threshold: float = 0.80

    @property
    def cors_origins(self) -> list[str]:
        return [item.strip() for item in self.backend_cors_origins.split(",") if item.strip()]

    @property
    def trusted_proxies(self) -> list[str]:
        return [item.strip() for item in self.trusted_proxy_ips.split(",") if item.strip()]

    @property
    def effective_model_asr_base_url(self) -> str:
        return (self.model_asr_base_url or "").strip() or self.model_bridge_base_url

    @property
    def health_check_timeout_seconds(self) -> float:
        return max(self.health_check_timeout_ms, 1) / 1000.0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
