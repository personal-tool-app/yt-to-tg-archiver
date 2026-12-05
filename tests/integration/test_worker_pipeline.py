"""Integration tests for Pipeline execution, cleanup, errors, and cancellation."""

from __future__ import annotations

import asyncio
import threading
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
from app.worker.media import MediaMeta
from app.worker.pipeline import Pipeline


def _fake_info(video_id: str = "dQw4w9WgXcQ") -> dict[str, Any]:
    return {
        "id": video_id,
        "title": "Sample Video",
        "channel": "Sample Channel",
        "upload_date": "20240101",
        "duration": 120,
        "availability": "public",
        "is_live": False,
        "formats": [
            {
                "format_id": "136",
                "vcodec": "avc1.4d401f",
                "acodec": "none",
                "height": 720,
                "filesize": 1000,
            },
            {
                "format_id": "140",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "filesize": 200,
            },
        ],
    }


def _write_fake_video(work_dir: Path, video_id: str, data: bytes) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    out = work_dir / f"{video_id}.mp4"
    out.write_bytes(data)
    return out


async def test_pipeline_happy_path_and_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()
    q = bus.subscribe()
    uploader = DummyUploader()
    pipe = Pipeline(cfg, repo, bus, uploader)

    async def fake_fetch(
        url: str, settings: Settings, cookie_copy: Path | None, **kw: Any
    ) -> dict[str, Any]:
        return _fake_info()

    async def fake_download(
        url: str,
        video_id: str,
        plan: downloader.FormatPlan,
        work_dir: Path,
        settings: Settings,
        cookie_copy: Path | None = None,
        *,
        on_progress: Any = None,
        **kw: Any,
    ) -> Path:
        out = await asyncio.to_thread(_write_fake_video, work_dir, video_id, b"video-bytes")
        if on_progress:
            on_progress(11, 11)
        return out

    async def fake_probe(path: Path, timeout_sec: float = 60.0) -> MediaMeta:
        return MediaMeta(duration=120.0, width=1280, height=720, codec="h264", size=11)

    async def fake_thumb(path: Path, dur: float, out_dir: Path, timeout_sec: float = 60.0) -> Path:
        t = out_dir / "thumb.jpg"
        t.write_bytes(b"jpg")
        return t

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)
    monkeypatch.setattr(downloader, "download", fake_download)
    monkeypatch.setattr(media, "probe", fake_probe)
    monkeypatch.setattr(media, "make_thumbnail", fake_thumb)

    try:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "dQw4w9WgXcQ",
                    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                }
            ]
        )
        job = await repo.claim_next_job()
        assert job is not None
        outcome = await pipe.process_job(job)
        assert outcome.status == "done"

        done_job = await repo.get_job(job["id"])
        assert done_job is not None
        assert done_job["status"] == "done"
        assert done_job["telegram_message_id"] == 101
        assert done_job["telegram_link"] == "https://t.me/c/1/101"
        assert done_job["file_size_bytes"] == 11
        assert not (cfg.tmp_dir / f"job_{job['id']}").exists()

        events = []
        while not q.empty():
            ev = q.get_nowait()
            if ev is not None:
                events.append(ev.event)
        assert "job_update" in events
        assert "progress" in events
        assert "stats" in events
        assert "log" in events
    finally:
        await conn.close()


async def test_pipeline_errors_cancel_and_shutdown_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn, max_attempts_default=3, backoff_base_sec=60, backoff_max_sec=1800)
    bus = EventBus()
    uploader = DummyUploader(step_delay=0.05, steps=5)
    pipe = Pipeline(cfg, repo, bus, uploader)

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
                {
                    "youtube_video_id": "ccccccccccc",
                    "url": "https://www.youtube.com/watch?v=ccccccccccc",
                },
            ]
        )

        # 1) Retryable download error -> back to pending with next_attempt_at
        async def fail_net(*args: Any, **kwargs: Any) -> dict[str, Any]:
            raise AppError.from_catalog("DOWNLOAD_FAILED", "network reset")

        monkeypatch.setattr(downloader, "fetch_info", fail_net)
        j1 = await repo.claim_next_job()
        assert j1 is not None
        out1 = await pipe.process_job(j1)
        assert out1.status == "pending"
        assert out1.error_code == "DOWNLOAD_FAILED"
        j1_after = await repo.get_job(j1["id"])
        assert j1_after is not None and j1_after["next_attempt_at"] is not None
        assert not (cfg.tmp_dir / f"job_{j1['id']}").exists()

        # 2) Non-retryable error -> failed immediately
        async def fail_priv(*args: Any, **kwargs: Any) -> dict[str, Any]:
            raise AppError.from_catalog("VIDEO_UNAVAILABLE", "Private video")

        monkeypatch.setattr(downloader, "fetch_info", fail_priv)
        j2 = await repo.claim_next_job()
        assert j2 is not None
        out2 = await pipe.process_job(j2)
        assert out2.status == "failed"
        assert not (cfg.tmp_dir / f"job_{j2['id']}").exists()

        # 3) Cancel user vs shutdown interrupt
        async def ok_fetch(*args: Any, **kwargs: Any) -> dict[str, Any]:
            return _fake_info("ccccccccccc")

        async def ok_download(
            url: str,
            video_id: str,
            plan: Any,
            work_dir: Path,
            settings: Any,
            cookie_copy: Any = None,
            **kw: Any,
        ) -> Path:
            return await asyncio.to_thread(_write_fake_video, work_dir, video_id, b"1234")

        async def ok_probe(path: Path, timeout_sec: float = 60.0) -> MediaMeta:
            return MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=4)

        async def ok_thumb(*args: Any, **kwargs: Any) -> None:
            return None

        monkeypatch.setattr(downloader, "fetch_info", ok_fetch)
        monkeypatch.setattr(downloader, "download", ok_download)
        monkeypatch.setattr(media, "probe", ok_probe)
        monkeypatch.setattr(media, "make_thumbnail", ok_thumb)

        j3 = await repo.claim_next_job()
        assert j3 is not None
        cancel_ev = threading.Event()
        reason = "shutdown"
        task = asyncio.create_task(
            pipe.process_job(j3, cancel_event=cancel_ev, cancel_reason_getter=lambda: reason)
        )
        await asyncio.sleep(0.06)
        cancel_ev.set()
        task.cancel()
        out3 = await task
        assert out3.status == "requeued"
        j3_after = await repo.get_job(j3["id"])
        assert (
            j3_after is not None and j3_after["status"] == "pending" and j3_after["attempts"] == 0
        )
        assert not (cfg.tmp_dir / f"job_{j3['id']}").exists()

        # Now user cancel -> failed CANCELLED
        j3_again = await repo.claim_next_job()
        assert j3_again is not None
        cancel_ev2 = threading.Event()
        reason = "user"
        task2 = asyncio.create_task(
            pipe.process_job(j3_again, cancel_event=cancel_ev2, cancel_reason_getter=lambda: reason)
        )
        await asyncio.sleep(0.06)
        cancel_ev2.set()
        task2.cancel()
        out3_cancel = await task2
        assert out3_cancel.status == "cancelled"
        j3_final = await repo.get_job(j3_again["id"])
        assert (
            j3_final is not None
            and j3_final["status"] == "failed"
            and j3_final["error_code"] == "CANCELLED"
        )
        assert not (cfg.tmp_dir / f"job_{j3_again['id']}").exists()
    finally:
        await conn.close()


async def test_cancel_after_mark_done_preserves_done_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()
    pipe = Pipeline(cfg, repo, bus, DummyUploader())

    async def fake_fetch(*a: Any, **kw: Any) -> dict[str, Any]:
        return _fake_info("postdone001")

    async def fake_download(
        url: str, video_id: str, plan: Any, work_dir: Path, *a: Any, **kw: Any
    ) -> Path:
        return await asyncio.to_thread(_write_fake_video, work_dir, video_id, b"ok")

    async def fake_probe(*a: Any, **kw: Any) -> MediaMeta:
        return MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=2)

    async def fake_thumb(*a: Any, **kw: Any) -> None:
        return None

    monkeypatch.setattr(downloader, "fetch_info", fake_fetch)
    monkeypatch.setattr(downloader, "download", fake_download)
    monkeypatch.setattr(media, "probe", fake_probe)
    monkeypatch.setattr(media, "make_thumbnail", fake_thumb)

    try:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "postdone001",
                    "url": "https://www.youtube.com/watch?v=postdone001",
                }
            ]
        )
        job = await repo.claim_next_job()
        assert job is not None

        task_holder: list[asyncio.Task[Any]] = []
        orig_mark_done = repo.mark_done

        async def wrapped_mark_done(*args: Any, **kwargs: Any) -> None:
            await orig_mark_done(*args, **kwargs)
            task_holder[0].cancel()

        monkeypatch.setattr(repo, "mark_done", wrapped_mark_done)

        task = asyncio.create_task(pipe.process_job(job, cancel_reason_getter=lambda: "shutdown"))
        task_holder.append(task)
        outcome = await task
        assert outcome.status == "done"

        final_job = await repo.get_job(int(job["id"]))
        assert final_job is not None and final_job["status"] == "done"
        assert not (cfg.tmp_dir / f"job_{job['id']}").exists()
    finally:
        await conn.close()
