"""Integration tests for TELEGRAM_AUTH auto-pause at startup and during upload."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import connect, init_db
from app.errors import AppError
from app.events import EventBus
from app.main import create_app
from app.repo import Repo
from app.worker import downloader, media
from app.worker import uploader as uploader_mod
from app.worker.manager import WorkerManager
from app.worker.media import MediaMeta
from app.worker.pipeline import Pipeline


def test_lifespan_pauses_worker_on_telegram_auth_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BadTgUploader:
        async def connect(self) -> None:
            raise AppError.from_catalog("TELEGRAM_AUTH", "Invalid bot token")

        async def disconnect(self) -> None:
            return None

        def is_connected(self) -> bool:
            return False

        async def upload(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("should not upload")

    monkeypatch.setattr(uploader_mod, "get_uploader", lambda *a, **kw: BadTgUploader())
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "get_uploader", lambda *a, **kw: BadTgUploader())

    cfg = Settings(
        app_env="test",
        upload_backend="telegram",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    application = create_app(cfg, start_worker=True)
    with TestClient(application) as client:
        assert client.get("/healthz").status_code == 200
        assert application.state.manager.state == "paused"
        # Persisted in DB
        # Check via state
        assert client.get("/healthz").json() == {"status": "ok"}


async def test_mid_upload_telegram_auth_requeues_job_and_pauses_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="telegram",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        job_cooldown_min_sec=0,
        job_cooldown_max_sec=0,
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()

    class MidFailUploader:
        async def connect(self) -> None:
            return None

        async def disconnect(self) -> None:
            return None

        def is_connected(self) -> bool:
            return True

        async def upload(self, *args: Any, **kwargs: Any) -> Any:
            raise AppError.from_catalog("TELEGRAM_AUTH", "Bot kicked from channel")

    async def fake_fetch(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "id": "dQw4w9WgXcQ",
            "title": "Test",
            "duration": 10,
            "formats": [
                {
                    "format_id": "18",
                    "vcodec": "avc1",
                    "acodec": "mp4a",
                    "height": 360,
                    "filesize": 100,
                }
            ],
        }

    def _mk(work_dir: Path, video_id: str) -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        p = work_dir / f"{video_id}.mp4"
        p.write_bytes(b"123")
        return p

    async def fake_dl(
        url: str, video_id: str, plan: Any, work_dir: Path, *a: Any, **kw: Any
    ) -> Path:
        return await asyncio.to_thread(_mk, work_dir, video_id)

    async def fake_probe(*args: Any, **kwargs: Any) -> MediaMeta:
        return MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=3)

    async def fake_thumb(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)
    monkeypatch.setattr(downloader, "download", fake_dl)
    monkeypatch.setattr(media, "probe", fake_probe)
    monkeypatch.setattr(media, "make_thumbnail", fake_thumb)

    pipe = Pipeline(cfg, repo, bus, MidFailUploader())
    manager = WorkerManager(cfg, repo, bus, pipe, disk_free_fn=lambda _: 2000 * 1024 * 1024)

    try:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "dQw4w9WgXcQ",
                    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                }
            ]
        )
        await manager.start()
        for _ in range(50):
            paused, reason = await repo.is_paused()
            if paused and reason == "TELEGRAM_AUTH":
                break
            await asyncio.sleep(0.02)

        assert await repo.is_paused() == (True, "TELEGRAM_AUTH")
        job = await repo.get_job(1)
        assert job is not None
        assert job["status"] == "pending"
        assert job["attempts"] == 0
    finally:
        await manager.stop()
        await conn.close()
