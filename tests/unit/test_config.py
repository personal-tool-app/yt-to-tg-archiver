"""Unit tests for application configuration and validators."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings


def test_test_env_defaults_and_properties() -> None:
    s = Settings(app_env="test", _env_file=None)
    assert s.max_file_size_mb == 1900
    assert s.max_file_size_bytes == 1900 * 1024 * 1024
    assert s.ladder == [720, 480, 360, 240]
    assert s.db_file == Path("./data/archiver.db")
    assert s.cookies_file == Path("./data/cookies.txt")
    assert s.tg_channel_abs_id is None


def test_env_example_loads_in_test_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    s = Settings(_env_file=".env.example")
    assert s.app_env == "test"
    assert s.max_file_size_mb == 1900
    assert s.ladder == [720, 480, 360, 240]


def test_tg_channel_abs_id() -> None:
    s = Settings(app_env="test", tg_channel_id=-1001234567890, _env_file=None)
    assert s.tg_channel_abs_id == 1234567890


@pytest.mark.parametrize("bad_size", [0, -1, 1951, 2500])
def test_max_file_size_limit(bad_size: int) -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", max_file_size_mb=bad_size, _env_file=None)


@pytest.mark.parametrize(
    "bad_ladder",
    ["", "480,720", "720,720", "720,0", "720,-240", "720,abc"],
)
def test_resolution_ladder_validation(bad_ladder: str) -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", resolution_ladder=bad_ladder, _env_file=None)


def test_min_max_range_validators() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", job_cooldown_min_sec=30, job_cooldown_max_sec=10, _env_file=None)
    with pytest.raises(ValidationError):
        Settings(app_env="test", ytdlp_sleep_min_sec=20, ytdlp_sleep_max_sec=5, _env_file=None)
    with pytest.raises(ValidationError):
        Settings(app_env="test", min_free_disk_mb=200, disk_hard_stop_mb=200, _env_file=None)


def test_production_requires_secrets_and_telegram() -> None:
    with pytest.raises(ValidationError, match="SESSION_SECRET"):
        Settings(
            app_env="production",
            session_secret="short",
            admin_password_hash="scrypt:16384:8:1:aa:bb",
            upload_backend="dummy",
            _env_file=None,
        )

    with pytest.raises(ValidationError, match="ADMIN_PASSWORD_HASH"):
        Settings(
            app_env="production",
            session_secret="x" * 32,
            admin_password_hash="",
            upload_backend="dummy",
            _env_file=None,
        )

    with pytest.raises(ValidationError, match="TG_API_ID"):
        Settings(
            app_env="production",
            session_secret="x" * 32,
            admin_password_hash="scrypt:16384:8:1:aa:bb",
            upload_backend="telegram",
            _env_file=None,
        )

    with pytest.raises(ValidationError, match="TG_CHANNEL_ID"):
        Settings(
            app_env="production",
            session_secret="x" * 32,
            admin_password_hash="scrypt:16384:8:1:aa:bb",
            upload_backend="telegram",
            tg_api_id=12345,
            tg_api_hash="abc",
            tg_bot_token="123:XYZ",
            tg_channel_id=-100,
            _env_file=None,
        )

    ok = Settings(
        app_env="production",
        session_secret="x" * 32,
        admin_password_hash="scrypt:16384:8:1:aa:bb",
        upload_backend="telegram",
        tg_api_id=12345,
        tg_api_hash="abc",
        tg_bot_token="123:XYZ",
        tg_channel_id=-1001234567890,
        _env_file=None,
    )
    assert ok.tg_channel_abs_id == 1234567890
