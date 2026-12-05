"""Integration tests for LOW_DISK pre-claim pause and DISK_HARD_STOP_MB mid-download abort."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.db import connect, init_db
from app.errors import AppError
from app.events import EventBus
from app.repo import Repo
from app.worker import downloader
from app.worker.dummy_uploader import DummyUploader
from app.worker.manager import WorkerManager
from app.worker.pipeline import Pipeline


async def test_disk_hard_stop_mid_download_aborts_and_cleans_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        min_free_disk_mb=100,
        disk_safety_mb=10,
        disk_hard_stop_mb=50,
        job_cooldown_min_sec=0,
        job_cooldown_max_sec=0,
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn, max_attempts_default=3, backoff_base_sec=60, backoff_max_sec=1800)
    bus = EventBus()

    async def fake_fetch(*a: Any, **kw: Any) -> dict[str, Any]:
        return {
            "id": "diskvid0001",
            "title": "Big Video",
            "duration": 60,
            "formats": [
                {
                    "format_id": "18",
                    "vcodec": "avc1",
                    "acodec": "mp4a",
                    "height": 360,
                    "filesize": 1000,
                }
            ],
        }

    class HardStopYdl:
        def __init__(self, opts: dict[str, Any]) -> None:
            self.opts = opts

        def __enter__(self) -> HardStopYdl:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def download(self, urls: list[str]) -> None:
            work = Path(self.opts["outtmpl"]).parent
            work.mkdir(parents=True, exist_ok=True)
            (work / "diskvid0001.mp4.part").write_bytes(b"partial-bytes")
            self.opts["progress_hooks"][0](
                {
                    "status": "downloading",
                    "downloaded_bytes": 500,
                    "info_dict": {"format_id": "18"},
                }
            )

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)

    orig_download = downloader.download

    async def wrapped_download(*args: Any, **kwargs: Any) -> Path:
        kwargs["disk_free_fn"] = lambda _: 10 * 1024 * 1024  # 10 MiB < 50 MiB hard stop
        kwargs["ydl_factory"] = HardStopYdl
        return await orig_download(*args, **kwargs)

    monkeypatch.setattr(downloader, "download", wrapped_download)

    pipe = Pipeline(cfg, repo, bus, DummyUploader())
    manager = WorkerManager(cfg, repo, bus, pipe, disk_free_fn=lambda _: 500 * 1024 * 1024)

    try:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "diskvid0001",
                    "url": "https://www.youtube.com/watch?v=diskvid0001",
                }
            ]
        )
        await manager.start()
        for _ in range(100):
            j = await repo.get_job(1)
            if (
                j is not None
                and j["error_code"] == "INSUFFICIENT_DISK"
                and manager._current_job_id is None
            ):
                break
            await asyncio.sleep(0.02)

        j = await repo.get_job(1)
        assert j is not None
        assert j["error_code"] == "INSUFFICIENT_DISK"
        assert j["status"] == "pending"  # retryable with backoff
        assert j["next_attempt_at"] is not None
        assert list(cfg.tmp_dir.iterdir()) == []

        # Now pre-claim LOW_DISK pause + resume 409 check
        manager._disk_free_fn = lambda _: 20 * 1024 * 1024  # < 100 MiB
        manager.wake()
        for _ in range(50):
            paused, reason = await repo.is_paused()
            if paused and reason == "LOW_DISK":
                break
            await asyncio.sleep(0.02)
        assert await repo.is_paused() == (True, "LOW_DISK")
        with pytest.raises(AppError) as exc:
            await manager.resume()
        assert exc.value.code == "LOW_DISK"
    finally:
        await manager.stop()
        await conn.close()
