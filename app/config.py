"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed configuration for YT-to-TG Archiver."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Telegram
    tg_api_id: int | None = None
    tg_api_hash: str = ""
    tg_bot_token: str = ""
    tg_channel_id: int | None = None
    tg_channel_username: str = ""
    tg_session_name: str = "archiver_bot"
    tg_max_flood_retries: int = Field(default=5, ge=0)
    upload_backend: Literal["telegram", "dummy"] = "telegram"

    # Web auth
    admin_username: str = "admin"
    admin_password_hash: str = ""
    session_secret: str = ""
    session_max_age_hours: int = Field(default=72, ge=1)
    cookie_secure: bool = True

    # Server
    app_env: Literal["production", "test"] = "production"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8080, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    sse_max_clients: int = Field(default=5, ge=1)
    sse_progress_interval_sec: float = Field(default=1.0, gt=0)
    max_enqueue_lines: int = Field(default=5000, ge=1)

    # Paths
    data_dir: Path = Path("./data")
    tmp_dir: Path = Path("./tmp")
    db_path: Path | None = None
    cookies_path: Path | None = None

    # Limits
    max_file_size_mb: int = Field(default=1900, gt=0)
    resolution_ladder: str = "720,480,360,240"
    min_free_disk_mb: int = Field(default=1024, ge=0)
    disk_safety_mb: int = Field(default=300, ge=0)
    disk_hard_stop_mb: int = Field(default=200, ge=0)

    # yt-dlp
    ytdlp_sleep_min_sec: int = Field(default=5, ge=0)
    ytdlp_sleep_max_sec: int = Field(default=15, ge=0)
    ytdlp_rate_limit: str = ""
    ytdlp_socket_timeout_sec: int = Field(default=30, gt=0)
    js_runtime: Literal["deno", "node", "quickjs", "bun"] = "deno"
    js_runtime_path: str = ""

    # Worker
    job_cooldown_min_sec: int = Field(default=5, ge=0)
    job_cooldown_max_sec: int = Field(default=20, ge=0)
    job_max_attempts: int = Field(default=3, ge=1)
    retry_backoff_base_sec: int = Field(default=60, ge=1)
    retry_backoff_max_sec: int = Field(default=1800, ge=1)
    yt_block_threshold: int = Field(default=3, ge=1)
    db_progress_flush_sec: float = Field(default=5.0, gt=0)

    @field_validator("tg_api_id", "tg_channel_id", mode="before")
    @classmethod
    def _empty_int_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("db_path", "cookies_path", mode="before")
    @classmethod
    def _empty_path_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("max_file_size_mb")
    @classmethod
    def _validate_max_file_size(cls, value: int) -> int:
        if value > 1950:
            raise ValueError("MAX_FILE_SIZE_MB must be <= 1950 (Telegram MTProto limit)")
        return value

    @field_validator("resolution_ladder")
    @classmethod
    def _validate_ladder(cls, value: str) -> str:
        parts = [p.strip() for p in value.split(",") if p.strip()]
        if not parts:
            raise ValueError("RESOLUTION_LADDER must contain at least one positive integer")
        try:
            heights = [int(p) for p in parts]
        except ValueError as exc:
            raise ValueError("RESOLUTION_LADDER must contain integers only") from exc
        if any(h <= 0 for h in heights):
            raise ValueError("RESOLUTION_LADDER heights must be > 0")
        if any(heights[i] <= heights[i + 1] for i in range(len(heights) - 1)):
            raise ValueError("RESOLUTION_LADDER must be strictly descending")
        return ",".join(str(h) for h in heights)

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> Settings:
        if self.job_cooldown_min_sec > self.job_cooldown_max_sec:
            raise ValueError("JOB_COOLDOWN_MIN_SEC must be <= JOB_COOLDOWN_MAX_SEC")
        if self.ytdlp_sleep_min_sec > self.ytdlp_sleep_max_sec:
            raise ValueError("YTDLP_SLEEP_MIN_SEC must be <= YTDLP_SLEEP_MAX_SEC")
        if self.retry_backoff_base_sec > self.retry_backoff_max_sec:
            raise ValueError("RETRY_BACKOFF_BASE_SEC must be <= RETRY_BACKOFF_MAX_SEC")
        if self.disk_hard_stop_mb >= self.min_free_disk_mb:
            raise ValueError("DISK_HARD_STOP_MB must be < MIN_FREE_DISK_MB")

        if self.app_env == "production":
            if not self.session_secret or len(self.session_secret) < 32:
                raise ValueError(
                    "SESSION_SECRET is required in production and must be at least 32 characters"
                )
            if not self.admin_password_hash:
                raise ValueError("ADMIN_PASSWORD_HASH is required in production")
            if self.upload_backend == "telegram":
                if not self.tg_api_id or not self.tg_api_hash or not self.tg_bot_token:
                    raise ValueError(
                        "TG_API_ID, TG_API_HASH, and TG_BOT_TOKEN are required when "
                        "UPLOAD_BACKEND=telegram in production"
                    )
                if self.tg_channel_id is None or not (
                    str(self.tg_channel_id).startswith("-100") and len(str(self.tg_channel_id)) > 4
                ):
                    raise ValueError("TG_CHANNEL_ID must be a valid channel ID starting with -100")
        return self

    @property
    def ladder(self) -> list[int]:
        """Resolution ladder heights in descending order."""
        return [int(x) for x in self.resolution_ladder.split(",") if x]

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def min_free_disk_bytes(self) -> int:
        return self.min_free_disk_mb * 1024 * 1024

    @property
    def disk_safety_bytes(self) -> int:
        return self.disk_safety_mb * 1024 * 1024

    @property
    def disk_hard_stop_bytes(self) -> int:
        return self.disk_hard_stop_mb * 1024 * 1024

    @property
    def db_file(self) -> Path:
        return self.db_path if self.db_path is not None else self.data_dir / "archiver.db"

    @property
    def cookies_file(self) -> Path:
        return self.cookies_path if self.cookies_path is not None else self.data_dir / "cookies.txt"

    @property
    def tg_channel_abs_id(self) -> int | None:
        if self.tg_channel_id is None:
            return None
        raw = str(self.tg_channel_id)
        if raw.startswith("-100") and len(raw) > 4:
            return int(raw[4:])
        return abs(self.tg_channel_id)

    @property
    def tg_session_path(self) -> Path:
        return self.data_dir / self.tg_session_name


@lru_cache
def get_settings() -> Settings:
    """Return cached application Settings."""
    return Settings()
