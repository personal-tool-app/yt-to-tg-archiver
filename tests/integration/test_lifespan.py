"""Integration tests for lifespan startup quick_check failure and log pruning."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.config import Settings
from app.main import create_app


async def test_lifespan_quick_check_failure_logs_critical_and_preserves_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.CRITICAL)

    async def bad_quick_check(_conn: object) -> tuple[bool, str]:
        return False, "corrupt page 42"

    monkeypatch.setattr("app.main.quick_check", bad_quick_check)

    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    app = create_app(cfg, start_worker=False)

    with pytest.raises(RuntimeError, match="quick_check failed"):
        async with app.router.lifespan_context(app):
            pass

    assert cfg.db_file.exists()
    assert any(
        rec.levelno == logging.CRITICAL and "quick_check" in rec.message for rec in caplog.records
    )
