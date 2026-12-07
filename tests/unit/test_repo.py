"""Unit tests for SQLite repository layer."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import connect, init_db
from app.errors import AppError
from app.repo import Repo


@pytest.fixture
async def repo(tmp_path: Path) -> Repo:
    conn = await connect(tmp_path / "repo.db")
    await init_db(conn)
    r = Repo(conn, max_attempts_default=3, backoff_base_sec=60, backoff_max_sec=1800)
    try:
        yield r
    finally:
        await conn.close()


async def test_enqueue_dedup_and_stats(repo: Repo) -> None:
    src = await repo.create_source(
        kind="video_list", input_url="https://youtu.be/aaaaaaaaaaa", status="ready"
    )
    items = [
        {
            "youtube_video_id": "aaaaaaaaaaa",
            "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "title": "Alpha 100%",
        },
        {
            "youtube_video_id": "bbbbbbbbbbb",
            "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb",
            "title": "Beta_two",
        },
    ]
    added, dup, existing = await repo.enqueue_videos(items, source_id=src["id"], priority=1)
    assert (added, dup, existing) == (2, 0, [])

    added2, dup2, existing2 = await repo.enqueue_videos(items, source_id=src["id"])
    assert added2 == 0
    assert dup2 == 2
    assert len(existing2) == 2
    assert existing2[0]["youtube_video_id"] == "aaaaaaaaaaa"
    assert existing2[0]["status"] == "pending"

    stats = await repo.get_stats()
    assert stats["total"] == 2
    assert stats["pending"] == 2
    assert stats["done_bytes"] == 0


async def test_list_jobs_filter_like_escape_and_pagination(repo: Repo) -> None:
    await repo.enqueue_videos(
        [
            {
                "youtube_video_id": "aaaaaaaaaaa",
                "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
                "title": "100% Real",
            },
            {
                "youtube_video_id": "bbbbbbbbbbb",
                "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb",
                "title": "Other_video",
            },
            {
                "youtube_video_id": "ccccccccccc",
                "url": "https://www.youtube.com/watch?v=ccccccccccc",
                "title": "Third",
            },
        ]
    )
    items_pct, total_pct = await repo.list_jobs(q="100%")
    assert total_pct == 1
    assert items_pct[0]["youtube_video_id"] == "aaaaaaaaaaa"

    items_under, total_under = await repo.list_jobs(q="_video")
    assert total_under == 1
    assert items_under[0]["youtube_video_id"] == "bbbbbbbbbbb"

    items_id, total_id = await repo.list_jobs(q="ccccccccccc")
    assert total_id == 1
    assert items_id[0]["title"] == "Third"

    page1, total_all = await repo.list_jobs(limit=2, offset=0, sort="id_asc")
    page2, _ = await repo.list_jobs(limit=2, offset=2, sort="id_asc")
    assert total_all == 3
    assert len(page1) == 2
    assert len(page2) == 1


async def test_logs_limit_200_and_app_state(repo: Repo) -> None:
    await repo.enqueue_videos(
        [{"youtube_video_id": "aaaaaaaaaaa", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"}]
    )
    job = (await repo.list_jobs())[0][0]
    for i in range(210):
        await repo.add_log(job["id"], "info", f"line {i}")
    logs = await repo.get_logs(job["id"], limit=300)
    assert len(logs) == 200
    assert logs[0]["message"] == "line 209"

    assert await repo.is_paused() == (False, None)
    await repo.set_paused(True, "USER")
    assert await repo.is_paused() == (True, "USER")
    await repo.set_paused(False)
    assert await repo.is_paused() == (False, None)


async def test_atomic_claim_priority_and_next_attempt(repo: Repo) -> None:
    await repo.enqueue_videos(
        [{"youtube_video_id": "aaaaaaaaaaa", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"}],
        priority=0,
    )
    await repo.enqueue_videos(
        [{"youtube_video_id": "bbbbbbbbbbb", "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb"}],
        priority=5,
    )
    claimed = await repo.claim_next_job(now="2026-12-05T10:00:00.000Z")
    assert claimed is not None
    assert claimed["youtube_video_id"] == "bbbbbbbbbbb"
    assert claimed["attempts"] == 1
    assert claimed["status"] == "downloading"
    assert claimed["phase_detail"] == "extracting"

    # Concurrency = 1: cannot claim second job while one is active
    second = await repo.claim_next_job(now="2026-12-05T10:00:00.000Z")
    assert second is None


async def test_backoff_60_120_failed_and_non_retryable(repo: Repo) -> None:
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
    t0 = "2026-12-05T10:00:00.000Z"
    # Attempt 1 -> pending + 60s
    j1 = await repo.claim_next_job(now=t0)
    assert j1 is not None
    st1 = await repo.mark_retry_or_failed(
        j1["id"], AppError.from_catalog("DOWNLOAD_FAILED", "net"), now=t0
    )
    assert st1 == "pending"
    row1 = await repo.get_job(j1["id"])
    assert row1 is not None and row1["next_attempt_at"] == "2026-12-05T10:01:00.000Z"

    # Not ready yet before next_attempt_at
    # Claim bbbbbbbbbbb instead, fail non-retryable -> failed immediately
    j2 = await repo.claim_next_job(now=t0)
    assert j2 is not None and j2["youtube_video_id"] == "bbbbbbbbbbb"
    st_nr = await repo.mark_retry_or_failed(
        j2["id"], AppError.from_catalog("VIDEO_UNAVAILABLE", "gone"), now=t0
    )
    assert st_nr == "failed"

    # j1 still not claimable before 10:01:00
    assert await repo.claim_next_job(now="2026-12-05T10:00:30.000Z") is None

    # Attempt 2 at 10:01:00 -> pending + 120s
    t1 = "2026-12-05T10:01:00.000Z"
    j1_b = await repo.claim_next_job(now=t1)
    assert j1_b is not None and j1_b["attempts"] == 2
    st2 = await repo.mark_retry_or_failed(
        j1_b["id"], AppError.from_catalog("DOWNLOAD_FAILED", "net"), now=t1
    )
    assert st2 == "pending"
    row2 = await repo.get_job(j1["id"])
    assert row2 is not None and row2["next_attempt_at"] == "2026-12-05T10:03:00.000Z"

    # Attempt 3 at 10:03:00 -> failed
    t2 = "2026-12-05T10:03:00.000Z"
    j1_c = await repo.claim_next_job(now=t2)
    assert j1_c is not None and j1_c["attempts"] == 3
    st3 = await repo.mark_retry_or_failed(
        j1_c["id"], AppError.from_catalog("DOWNLOAD_FAILED", "net"), now=t2
    )
    assert st3 == "failed"


async def test_transitions_delete_and_recover(repo: Repo) -> None:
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
    job = await repo.claim_next_job()
    assert job is not None

    # Cannot delete active job
    with pytest.raises(AppError) as exc_del:
        await repo.delete_job(job["id"])
    assert exc_del.value.code == "JOB_ACTIVE"
    assert exc_del.value.http_status == 409

    # Invalid transition: downloading -> done directly without uploading
    with pytest.raises(AppError) as exc_tr:
        await repo.mark_done(job["id"], -1001, 1, "https://t.me/c/1/1")
    assert exc_tr.value.code == "INVALID_TRANSITION"

    # Recover resets downloading/uploading -> pending without incrementing net attempts
    recovered = await repo.recover_jobs()
    assert recovered == 1
    rec_job = await repo.get_job(job["id"])
    assert rec_job is not None
    assert rec_job["status"] == "pending"
    assert rec_job["attempts"] == 0
    assert rec_job["phase_detail"] is None
    logs = await repo.get_logs(job["id"])
    assert any("Phục hồi sau restart" in lg["message"] for lg in logs)

    # Full happy lifecycle
    c = await repo.claim_next_job()
    assert c is not None
    await repo.mark_uploading(c["id"], 123456)
    await repo.mark_done(c["id"], -100123, 99, "https://t.me/c/123/99", file_size_bytes=123456)
    done_job = await repo.get_job(c["id"])
    assert (
        done_job is not None
        and done_job["status"] == "done"
        and done_job["progress_percent"] == 100
    )

    # Bulk delete done
    deleted = await repo.delete_bulk("done")
    assert deleted == 1
    with pytest.raises(AppError) as exc_bulk:
        await repo.delete_bulk("uploading")
    assert exc_bulk.value.code == "JOB_ACTIVE"


async def test_retry_requeue_and_no_compatible_format_cap(repo: Repo) -> None:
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
    t0 = "2026-12-05T10:00:00.000Z"
    j1 = await repo.claim_next_job(now=t0)
    assert j1 is not None
    # Simulate shutdown interrupt -> attempts back to 0, status pending
    await repo.requeue_active_after_interrupt(j1["id"])
    r1 = await repo.get_job(j1["id"])
    assert r1 is not None and r1["status"] == "pending" and r1["attempts"] == 0

    # NO_COMPATIBLE_FORMAT has max_retries_override=1 (max 2 total attempts)
    j1_a = await repo.claim_next_job(now=t0)
    assert j1_a is not None
    st_a = await repo.mark_retry_or_failed(
        j1_a["id"], AppError.from_catalog("NO_COMPATIBLE_FORMAT", "no fmt"), now=t0
    )
    assert st_a == "pending"

    t1 = "2026-12-05T10:02:00.000Z"
    j1_b = await repo.claim_next_job(now=t1)
    assert j1_b is not None and j1_b["id"] == j1_a["id"] and j1_b["attempts"] == 2
    st_b = await repo.mark_retry_or_failed(
        j1_b["id"], AppError.from_catalog("NO_COMPATIBLE_FORMAT", "no fmt"), now=t1
    )
    assert st_b == "failed"

    # Manual retry resets attempts=0
    retried = await repo.retry_job(j1["id"])
    assert retried["status"] == "pending" and retried["attempts"] == 0

    # Fail both and test retry_all_failed
    c1 = await repo.claim_next_job(now=t1)
    assert c1 is not None
    await repo.mark_failed(c1["id"], AppError.from_catalog("CANCELLED", "stop"), now=t1)
    c2 = await repo.claim_next_job(now=t1)
    assert c2 is not None
    await repo.mark_failed(c2["id"], AppError.from_catalog("VIDEO_UNAVAILABLE", "gone"), now=t1)

    count = await repo.retry_all_failed()
    assert count == 2
    stats = await repo.get_stats()
    assert stats["pending"] == 2 and stats["failed"] == 0


async def test_retry_job_rejects_active_job(repo: Repo) -> None:
    await repo.enqueue_videos(
        [{"youtube_video_id": "aaaaaaaaaaa", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"}]
    )
    claimed = await repo.claim_next_job()
    assert claimed is not None and claimed["status"] == "downloading"
    with pytest.raises(AppError) as exc_info:
        await repo.retry_job(claimed["id"])
    assert exc_info.value.code == "INVALID_TRANSITION"
    assert exc_info.value.http_status == 409
