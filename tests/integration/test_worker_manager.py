"""Integration tests for WorkerManager concurrency=1, pause/resume, breaker, and LOW_DISK."""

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
from app.worker import downloader, media
from app.worker.dummy_uploader import DummyUploader
from app.worker.manager import WorkerManager
from app.worker.media import MediaMeta
from app.worker.pipeline import Pipeline


def _cfg(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "upload_backend": "dummy",
        "data_dir": tmp_path / "data",
        "tmp_dir": tmp_path / "tmp",
        "job_cooldown_min_sec": 0,
        "job_cooldown_max_sec": 0,
        "yt_block_threshold": 3,
        "min_free_disk_mb": 100,
        "disk_hard_stop_mb": 10,
        "_env_file": None,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _write_dummy(work_dir: Path, video_id: str) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    p = work_dir / f"{video_id}.mp4"
    p.write_bytes(b"123456")
    return p


async def test_manager_concurrency_1_and_five_jobs_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _cfg(tmp_path)
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()
    uploader = DummyUploader(step_delay=0.01, steps=2)
    pipe = Pipeline(cfg, repo, bus, uploader)
    manager = WorkerManager(cfg, repo, bus, pipe, disk_free_fn=lambda _: 500 * 1024 * 1024)

    max_seen_active = 0

    async def fake_fetch(
        url: str, settings: Settings, cookie_copy: Any = None, **kw: Any
    ) -> dict[str, Any]:
        nonlocal max_seen_active
        max_seen_active = max(max_seen_active, await repo.count_active())
        vid = url.rsplit("v=", 1)[-1]
        return {
            "id": vid,
            "title": f"Title {vid}",
            "duration": 10,
            "formats": [
                {
                    "format_id": "18",
                    "vcodec": "avc1.42001E",
                    "acodec": "mp4a.40.2",
                    "height": 360,
                    "filesize": 100,
                }
            ],
        }

    async def fake_download(
        url: str,
        video_id: str,
        plan: Any,
        work_dir: Path,
        settings: Any,
        cookie_copy: Any = None,
        **kw: Any,
    ) -> Path:
        nonlocal max_seen_active
        max_seen_active = max(max_seen_active, await repo.count_active())
        return await asyncio.to_thread(_write_dummy, work_dir, video_id)

    async def fake_probe(path: Path, timeout_sec: float = 60.0) -> MediaMeta:
        return MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=6)

    async def fake_thumb(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)
    monkeypatch.setattr(downloader, "download", fake_download)
    monkeypatch.setattr(media, "probe", fake_probe)
    monkeypatch.setattr(media, "make_thumbnail", fake_thumb)

    try:
        items = [
            {
                "youtube_video_id": f"vid0000000{i}",
                "url": f"https://www.youtube.com/watch?v=vid0000000{i}",
            }
            for i in range(5)
        ]
        await repo.enqueue_videos(items)
        await manager.start()

        for _ in range(100):
            stats = await repo.get_stats()
            if stats["done"] == 5:
                break
            await asyncio.sleep(0.03)

        stats = await repo.get_stats()
        assert stats["done"] == 5
        assert max_seen_active == 1
        assert await repo.count_active() == 0
    finally:
        await manager.stop()
        await conn.close()


async def test_manager_graceful_pause_persistence_and_circuit_breaker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _cfg(tmp_path)
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn, max_attempts_default=3, backoff_base_sec=60, backoff_max_sec=1800)
    bus = EventBus()
    uploader = DummyUploader(step_delay=0.05, steps=3)
    pipe = Pipeline(cfg, repo, bus, uploader)
    manager = WorkerManager(cfg, repo, bus, pipe, disk_free_fn=lambda _: 500 * 1024 * 1024)

    async def ok_fetch(url: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "id": "aaaaaaaaaaa",
            "title": "A",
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

    async def ok_dl(
        url: str, video_id: str, plan: Any, work_dir: Path, *args: Any, **kwargs: Any
    ) -> Path:
        return await asyncio.to_thread(_write_dummy, work_dir, video_id)

    async def ok_probe(*args: Any, **kwargs: Any) -> MediaMeta:
        return MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=6)

    async def ok_thumb(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(downloader, "fetch_info", ok_fetch)
    monkeypatch.setattr(downloader, "download", ok_dl)
    monkeypatch.setattr(media, "probe", ok_probe)
    monkeypatch.setattr(media, "make_thumbnail", ok_thumb)

    try:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "aaaaaaaaaaa",
                    "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
                },
                {
                    "youtube_video_id": "bbbbbbbbbbb",
                    "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb",
                },
            ]
        )
        await manager.start()
        for _ in range(50):
            if manager.state == "busy":
                break
            await asyncio.sleep(0.01)

        snap = await manager.pause("USER")
        assert snap["state"] == "pausing"
        assert snap["paused"] is True

        for _ in range(50):
            if manager.state == "paused":
                break
            await asyncio.sleep(0.02)
        assert manager.state == "paused"

        # Job 1 finished, job 2 stayed pending
        j1 = await repo.get_job(1)
        j2 = await repo.get_job(2)
        assert j1 is not None and j1["status"] == "done"
        assert j2 is not None and j2["status"] == "pending"

        # Restart persistence: a new manager starts paused
        await manager.stop()
        m2 = WorkerManager(cfg, repo, bus, pipe, disk_free_fn=lambda _: 500 * 1024 * 1024)
        await m2.start()
        assert m2.state == "paused"

        # Now make fetch_info fail with BOT_DETECTED 3 times -> YOUTUBE_BLOCKED
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "ccccccccccc",
                    "url": "https://www.youtube.com/watch?v=ccccccccccc",
                },
                {
                    "youtube_video_id": "ddddddddddd",
                    "url": "https://www.youtube.com/watch?v=ddddddddddd",
                },
            ]
        )

        async def bot_fail(*args: Any, **kwargs: Any) -> dict[str, Any]:
            raise AppError.from_catalog("BOT_DETECTED", "Sign in to confirm you're not a bot")

        monkeypatch.setattr(downloader, "fetch_info", bot_fail)
        await m2.resume()
        for _ in range(100):
            paused_now, reason_now = await repo.is_paused()
            if paused_now and reason_now == "YOUTUBE_BLOCKED":
                break
            await asyncio.sleep(0.02)

        paused_now, reason_now = await repo.is_paused()
        assert paused_now is True
        assert reason_now == "YOUTUBE_BLOCKED"
        await m2.stop()
    finally:
        await manager.stop()
        await conn.close()


async def test_manager_low_disk_auto_pause_and_resume_409(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, min_free_disk_mb=100)
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()
    uploader = DummyUploader()
    pipe = Pipeline(cfg, repo, bus, uploader)
    manager = WorkerManager(cfg, repo, bus, pipe, disk_free_fn=lambda _: 10 * 1024 * 1024)

    try:
        await manager.start()
        for _ in range(50):
            paused, reason = await repo.is_paused()
            if paused and reason == "LOW_DISK":
                break
            await asyncio.sleep(0.02)
        assert await repo.is_paused() == (True, "LOW_DISK")

        with pytest.raises(AppError) as exc:
            await manager.resume()
        assert exc.value.code == "LOW_DISK"
        assert exc.value.http_status == 409
    finally:
        await manager.stop()
        await conn.close()
