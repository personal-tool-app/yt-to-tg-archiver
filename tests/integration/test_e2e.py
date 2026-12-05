"""End-to-end 10-job test covering priority, concurrency<=1, pause, cancel, retry, and restart."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.auth import hash_password
from app.config import Settings
from app.main import create_app
from app.worker import downloader, media
from app.worker.media import MediaMeta


async def test_e2e_10_jobs_priority_pause_cancel_retry_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        cookie_secure=False,
        session_secret="e2e-test-secret-0123456789abcdef01",
        admin_username="admin",
        admin_password_hash=hash_password("secret123"),
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        min_free_disk_mb=1,
        disk_hard_stop_mb=0,
        job_cooldown_min_sec=0,
        job_cooldown_max_sec=0,
        _env_file=None,
    )

    processed_order: list[str] = []
    max_active = 0

    def _mk(work_dir: Path, video_id: str) -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        p = work_dir / f"{video_id}.mp4"
        p.write_bytes(b"e2e-video-bytes")
        return p

    app_ref: dict[str, Any] = {}

    async def fake_fetch(url: str, *a: Any, **kw: Any) -> dict[str, Any]:
        vid = url.rsplit("v=", 1)[-1]
        app_obj = app_ref["app"]
        nonlocal max_active
        max_active = max(max_active, await app_obj.state.repo.count_active())
        return {
            "id": vid,
            "title": f"E2E {vid}",
            "channel": "E2E Channel",
            "upload_date": "20261201",
            "duration": 30,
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
        await asyncio.sleep(0.02)
        return await asyncio.to_thread(_mk, work_dir, video_id)

    async def fake_probe(*a: Any, **kw: Any) -> MediaMeta:
        return MediaMeta(duration=30.0, width=640, height=360, codec="h264", size=15)

    async def fake_thumb(*a: Any, **kw: Any) -> None:
        return None

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)
    monkeypatch.setattr(downloader, "download", fake_dl)
    monkeypatch.setattr(media, "probe", fake_probe)
    monkeypatch.setattr(media, "make_thumbnail", fake_thumb)

    # First run: enqueue 9 normal priority + 1 high priority, cancel one, pause, shutdown
    app1 = create_app(cfg, start_worker=True)
    app_ref["app"] = app1
    async with (
        app1.router.lifespan_context(app1),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app1),
            base_url="http://test",
        ) as client,
    ):
        await client.post(
            "/login",
            data={"username": "admin", "password": "secret123"},
            follow_redirects=False,
        )

        # Enqueue 9 normal jobs
        lines_9 = "\n".join(f"https://www.youtube.com/watch?v=e2ejob0000{i}" for i in range(9))
        # Pause first so priority job can be queued before worker starts claiming
        await client.post("/api/worker/pause")
        r1 = await client.post("/api/jobs/enqueue", json={"input": lines_9, "priority": 0})
        assert r1.status_code == 202 and r1.json()["videos"]["added"] == 9

        r2 = await client.post(
            "/api/jobs/enqueue",
            json={"input": "https://www.youtube.com/watch?v=e2eprio0009", "priority": 10},
        )
        assert r2.status_code == 202 and r2.json()["videos"]["added"] == 1

        # Patch mark_done to record completion order cleanly
        orig_mark_done = app1.state.repo.mark_done

        async def tracked_done(job_id: int, *a: Any, **kw: Any) -> None:
            job = await app1.state.repo.get_job(job_id)
            if job:
                processed_order.append(job["youtube_video_id"])
            await orig_mark_done(job_id, *a, **kw)

        monkeypatch.setattr(app1.state.repo, "mark_done", tracked_done)

        await client.post("/api/worker/resume")
        # Wait until at least 3 jobs complete, then cancel active job and pause
        for _ in range(100):
            st = (await client.get("/api/stats")).json()
            if st["done"] >= 3:
                break
            await asyncio.sleep(0.02)

        wk = (await client.get("/api/worker")).json()
        if wk["current_job_id"]:
            await client.post(f"/api/jobs/{wk['current_job_id']}/cancel")
        await client.post("/api/worker/pause")
        for _ in range(50):
            if (await client.get("/api/worker")).json()["state"] == "paused":
                break
            await asyncio.sleep(0.02)
        await client.post("/api/jobs/retry-failed")
        await client.post("/api/worker/resume")
        # Allow simulated restart mid-queue
        await asyncio.sleep(0.05)

    # Second run (simulated restart on same DB): finish all 10 jobs
    app2 = create_app(cfg, start_worker=True)
    app_ref["app"] = app2
    async with (
        app2.router.lifespan_context(app2),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app2),
            base_url="http://test",
        ) as client2,
    ):
        await client2.post(
            "/login",
            data={"username": "admin", "password": "secret123"},
            follow_redirects=False,
        )
        for _ in range(150):
            st = (await client2.get("/api/stats")).json()
            wk2 = (await client2.get("/api/worker")).json()
            if st["done"] == 10 and wk2["current_job_id"] is None:
                break
            await asyncio.sleep(0.03)

        final_stats = (await client2.get("/api/stats")).json()
        assert final_stats["done"] == 10
        assert final_stats["failed"] == 0
        assert max_active <= 1
        assert await app2.state.repo.count_active() == 0
        assert processed_order[0] == "e2eprio0009"
        assert [p for p in cfg.tmp_dir.iterdir() if p.name != ".gitkeep"] == []
