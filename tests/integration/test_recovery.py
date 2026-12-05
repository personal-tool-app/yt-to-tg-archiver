"""Integration tests for crash/kill-9 recovery and orphan tmp cleanup."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.db import connect, init_db
from app.main import create_app
from app.repo import Repo
from app.worker import downloader, media
from app.worker.media import MediaMeta


async def test_simulated_kill9_recovery_downloading_and_uploading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        min_free_disk_mb=1,
        disk_hard_stop_mb=0,
        job_cooldown_min_sec=0,
        job_cooldown_max_sec=0,
        _env_file=None,
    )

    # Seed DB simulating sudden kill-9 mid-downloading and mid-uploading + orphan tmp files
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    await repo.enqueue_videos(
        [
            {
                "youtube_video_id": "dl_job_0001",
                "url": "https://www.youtube.com/watch?v=dl_job_0001",
            },
            {
                "youtube_video_id": "up_job_0002",
                "url": "https://www.youtube.com/watch?v=up_job_0002",
            },
        ]
    )
    await conn.execute(
        "UPDATE jobs SET status='downloading', attempts=1, "
        "phase_detail='merging', progress_percent=45 WHERE id=1"
    )
    await conn.execute(
        "UPDATE jobs SET status='uploading', attempts=2, "
        "phase_detail='flood_wait', progress_percent=80 WHERE id=2"
    )
    await conn.close()

    orphan1 = cfg.tmp_dir / "job_1"
    orphan2 = cfg.tmp_dir / "job_2"
    orphan1.mkdir(parents=True)
    orphan2.mkdir(parents=True)
    (orphan1 / "partial.mp4").write_bytes(b"123")
    (orphan2 / "merged.mp4").write_bytes(b"456")

    def _mk(work_dir: Path, video_id: str) -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        p = work_dir / f"{video_id}.mp4"
        p.write_bytes(b"video")
        return p

    async def fake_fetch(url: str, *a: Any, **kw: Any) -> dict[str, Any]:
        vid = url.rsplit("v=", 1)[-1]
        return {
            "id": vid,
            "title": f"Recovered {vid}",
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

    async def fake_dl(
        url: str, video_id: str, plan: Any, work_dir: Path, *a: Any, **kw: Any
    ) -> Path:
        return await asyncio.to_thread(_mk, work_dir, video_id)

    async def fake_probe(*a: Any, **kw: Any) -> MediaMeta:
        return MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=5)

    async def fake_thumb(*a: Any, **kw: Any) -> None:
        return None

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)
    monkeypatch.setattr(downloader, "download", fake_dl)
    monkeypatch.setattr(media, "probe", fake_probe)
    monkeypatch.setattr(media, "make_thumbnail", fake_thumb)

    # First verify startup recovery state without starting worker
    app_check = create_app(cfg, start_worker=False)
    async with app_check.router.lifespan_context(app_check):
        assert not orphan1.exists()
        assert not orphan2.exists()
        j1 = await app_check.state.repo.get_job(1)
        j2 = await app_check.state.repo.get_job(2)
        assert j1 is not None and j1["status"] == "pending" and j1["attempts"] == 0
        assert j2 is not None and j2["status"] == "pending" and j2["attempts"] == 1
        assert j1["phase_detail"] is None and j2["phase_detail"] is None
        logs1 = await app_check.state.repo.get_logs(1)
        assert any("Phục hồi sau restart" in lg["message"] for lg in logs1)

    # Now start with worker enabled and let both recovered jobs complete
    app_run = create_app(cfg, start_worker=True)
    async with app_run.router.lifespan_context(app_run):
        for _ in range(100):
            stats = await app_run.state.repo.get_stats()
            if stats["done"] == 2:
                break
            await asyncio.sleep(0.03)
        stats = await app_run.state.repo.get_stats()
        assert stats["done"] == 2
        assert list(cfg.tmp_dir.iterdir()) == []
