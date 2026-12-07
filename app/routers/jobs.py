"""Jobs, queue operations, sources, and stats REST API endpoints."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError

from app.auth import require_auth
from app.db import utcnow_iso
from app.errors import AppError
from app.schemas import (
    BulkDeleteOut,
    CancelJobOut,
    EnqueueRequest,
    EnqueueResponse,
    EnqueueVideosSummary,
    ExistingJobOut,
    JobDetailOut,
    JobsListOut,
    RetryAllOut,
    RetryJobOut,
    SourceBriefOut,
    SourceOut,
    StatsOut,
)
from app.urls import parse_input
from app.worker.extractor import resolve_source

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])
_MAX_ENQUEUE_BODY_BYTES = 1024 * 1024


@router.post("/jobs/enqueue", status_code=202, response_model=EnqueueResponse)
async def enqueue_jobs(request: Request) -> EnqueueResponse:
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > _MAX_ENQUEUE_BODY_BYTES:
        raise AppError("VALIDATION_ERROR", "Nội dung gửi lên vượt quá 1 MB.", http_status=413)

    raw_body = await request.body()
    if len(raw_body) > _MAX_ENQUEUE_BODY_BYTES:
        raise AppError("VALIDATION_ERROR", "Nội dung gửi lên vượt quá 1 MB.", http_status=413)

    try:
        payload = EnqueueRequest.model_validate_json(raw_body)
    except ValidationError as exc:
        details = exc.errors()
        msg = details[0].get("msg", "Dữ liệu không hợp lệ.") if details else "Dữ liệu không hợp lệ."
        raise AppError("VALIDATION_ERROR", str(msg), http_status=422) from exc

    settings = request.app.state.settings
    repo = request.app.state.repo
    bus = request.app.state.bus
    manager = request.app.state.manager
    bg_tasks: set[asyncio.Task[Any]] = request.app.state.bg_tasks

    items, invalid_lines = parse_input(payload.input, max_lines=settings.max_enqueue_lines)
    videos = [it for it in items if it.kind == "video" and it.video_id and it.canonical_url]
    sources_parsed = [it for it in items if it.kind in ("channel", "playlist") and it.canonical_url]

    if not videos and not sources_parsed:
        raise AppError("NO_VALID_URL", "Không có URL YouTube hợp lệ.", http_status=422)

    added = 0
    duplicates = 0
    existing: list[ExistingJobOut] = []

    if videos:
        first_url = videos[0].canonical_url or ""
        summary_url = f"{first_url} (+{len(videos) - 1})" if len(videos) > 1 else first_url
        vid_source = await repo.create_source(
            kind="video_list",
            input_url=summary_url[:500],
            status="ready",
            total_found=len(videos),
        )
        video_rows = [{"youtube_video_id": v.video_id, "url": v.canonical_url} for v in videos]
        added, duplicates, existing_raw = await repo.enqueue_videos(
            video_rows,
            source_id=vid_source["id"],
            priority=payload.priority,
        )
        existing = [ExistingJobOut(**row) for row in existing_raw]
        await repo.update_source(
            vid_source["id"],
            added=added,
            duplicates=duplicates,
            invalid=len(invalid_lines),
            finished_at=utcnow_iso(),
        )
        if added > 0:
            manager.wake()
            bus.publish("stats", await repo.get_stats())

    sources_out: list[SourceBriefOut] = []
    for src_item in sources_parsed:
        assert src_item.canonical_url is not None
        src = await repo.create_source(
            kind=src_item.kind,
            input_url=src_item.canonical_url,
            status="resolving",
        )
        task = asyncio.create_task(
            resolve_source(
                src["id"],
                src_item.canonical_url,
                src_item.kind,
                payload.channel_tabs,
                settings,
                repo,
                bus,
                priority=payload.priority,
                wake_fn=manager.wake,
            )
        )
        bg_tasks.add(task)
        task.add_done_callback(bg_tasks.discard)
        sources_out.append(
            SourceBriefOut(
                id=src["id"],
                kind=src["kind"],
                input_url=src["input_url"],
                status=src["status"],
            )
        )

    return EnqueueResponse(
        videos=EnqueueVideosSummary(
            added=added,
            duplicates=duplicates,
            invalid=len(invalid_lines),
            existing=existing,
        ),
        sources=sources_out,
        invalid_lines=invalid_lines,
    )


@router.get("/jobs", response_model=JobsListOut)
async def list_jobs(
    request: Request,
    status: Literal["pending", "downloading", "uploading", "done", "failed"] | None = None,
    q: str | None = None,
    source_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    sort: Literal["queue", "id_asc", "id_desc", "updated_desc"] = "queue",
) -> JobsListOut:
    repo = request.app.state.repo
    items, total = await repo.list_jobs(
        status=status,
        q=q,
        source_id=source_id,
        limit=limit,
        offset=offset,
        sort=sort,
    )
    return JobsListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
async def get_job_detail(request: Request, job_id: int) -> JobDetailOut:
    repo = request.app.state.repo
    job = await repo.get_job(job_id)
    if job is None:
        raise AppError("NOT_FOUND", "Không tìm thấy video.", http_status=404)
    logs = await repo.get_logs(job_id, limit=50)
    return JobDetailOut(**job, logs=logs)


@router.post("/jobs/retry-failed", response_model=RetryAllOut)
async def retry_all_failed(request: Request) -> RetryAllOut:
    repo = request.app.state.repo
    bus = request.app.state.bus
    manager = request.app.state.manager
    retried = await repo.retry_all_failed()
    if retried > 0:
        manager.wake()
        bus.publish("stats", await repo.get_stats())
    return RetryAllOut(retried=retried)


@router.post("/jobs/{job_id}/retry", response_model=RetryJobOut)
async def retry_job(request: Request, job_id: int) -> RetryJobOut:
    repo = request.app.state.repo
    bus = request.app.state.bus
    manager = request.app.state.manager
    job = await repo.retry_job(job_id)
    manager.wake()
    bus.publish(
        "job_update",
        {
            "job_id": job["id"],
            "youtube_video_id": job["youtube_video_id"],
            "status": job["status"],
            "phase_detail": job["phase_detail"],
            "wait_until": job["wait_until"],
            "title": job["title"],
            "channel_title": job["channel_title"],
            "duration_sec": job["duration_sec"],
            "error_code": job["error_code"],
            "error_message": job["error_message"],
            "telegram_link": job["telegram_link"],
            "attempts": job["attempts"],
            "next_attempt_at": job["next_attempt_at"],
        },
    )
    bus.publish("stats", await repo.get_stats())
    return RetryJobOut(id=job["id"], status=job["status"])


@router.post("/jobs/{job_id}/cancel", status_code=202, response_model=CancelJobOut)
async def cancel_job(request: Request, job_id: int) -> CancelJobOut:
    manager = request.app.state.manager
    await manager.cancel_current(job_id)
    return CancelJobOut(id=job_id, cancelling=True)


@router.delete("/jobs/{job_id}", status_code=204)
async def delete_job(request: Request, job_id: int) -> Response:
    repo = request.app.state.repo
    bus = request.app.state.bus
    await repo.delete_job(job_id)
    bus.publish("stats", await repo.get_stats())
    return Response(status_code=204)


@router.delete("/jobs", response_model=BulkDeleteOut)
async def delete_jobs_bulk(
    request: Request,
    status: str = Query(...),
) -> BulkDeleteOut:
    repo = request.app.state.repo
    bus = request.app.state.bus
    deleted = await repo.delete_bulk(status)
    bus.publish("stats", await repo.get_stats())
    return BulkDeleteOut(deleted=deleted)


@router.get("/sources/{source_id}", response_model=SourceOut)
async def get_source(request: Request, source_id: int) -> SourceOut:
    repo = request.app.state.repo
    src = await repo.get_source(source_id)
    if src is None:
        raise AppError("NOT_FOUND", "Không tìm thấy nguồn danh sách.", http_status=404)
    return SourceOut(**src)


@router.get("/stats", response_model=StatsOut)
async def get_stats(request: Request) -> StatsOut:
    repo = request.app.state.repo
    stats = await repo.get_stats()
    return StatsOut(**stats)
