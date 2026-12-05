"""Integration tests for minimal lifespan and /healthz endpoint."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_healthz_and_lifespan_recovery(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    tmp_dir = tmp_path / "tmp"
    orphan = tmp_dir / "job_99"
    orphan.mkdir(parents=True)
    (orphan / "part.mp4").write_bytes(b"123")

    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=data_dir,
        tmp_dir=tmp_dir,
        _env_file=None,
    )
    application = create_app(cfg, start_worker=False)
    with TestClient(application) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}
        assert not orphan.exists()
