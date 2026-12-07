"""HTML dashboard and HTMX partial routes (UI_DESIGN_RULES.md)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.auth import require_auth
from app.errors import AppError
from app.routers.settings import _read_cookies_file_summary
from app.system import get_sse_system_payload
from app.ui_copy import STATUS_LABEL, copy_bundle, error_copy

router = APIRouter(dependencies=[Depends(require_auth)])
_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


def _filesize_vi(num_bytes: int | float | None) -> str:
    if not num_bytes:
        return "0 MB"
    b = float(num_bytes)
    gb = 1024 * 1024 * 1024
    mb = 1024 * 1024
    if b >= gb:
        return f"{b / gb:.1f}".replace(".", ",") + " GB"
    return f"{max(1, round(b / mb))} MB"


def _duration_vi(secs: int | float | None) -> str:
    if secs is None:
        return ""
    total = max(0, int(secs))
    if total < 60:
        return f"{total} giây"
    hours, rem = divmod(total, 3600)
    minutes = rem // 60
    if hours > 0:
        return f"{hours} giờ {minutes} phút" if minutes > 0 else f"{hours} giờ"
    return f"{minutes} phút"


def _int_vi(val: int | float | None) -> str:
    if val is None:
        return "0"
    return f"{int(val):,}".replace(",", ".")


def _date_vi(raw: str | None) -> str:
    if not raw:
        return ""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw.strip())
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    return raw


_TEMPLATES.env.filters["filesize"] = _filesize_vi
_TEMPLATES.env.filters["duration_vi"] = _duration_vi
_TEMPLATES.env.filters["status_label"] = lambda s: STATUS_LABEL.get(str(s), str(s))
_TEMPLATES.env.filters["error_copy"] = error_copy
_TEMPLATES.env.filters["int_vi"] = _int_vi
_TEMPLATES.env.filters["date_vi"] = _date_vi


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    settings = request.app.state.settings
    repo = request.app.state.repo
    manager = request.app.state.manager

    stats = await repo.get_stats()
    worker = await manager.snapshot()
    active_job = await repo.get_active_job()
    next_job = await repo.get_next_pending_preview()
    system = await asyncio.to_thread(get_sse_system_payload, settings)
    exists, size_bytes, ck_parsed = await asyncio.to_thread(
        _read_cookies_file_summary, settings.cookies_file
    )
    cookies_updated_at = (await repo.get_state("cookies_updated_at") or None) if exists else None
    cookies_status = {
        "exists": exists,
        "size_bytes": size_bytes,
        "updated_at": cookies_updated_at,
        "youtube_cookie_count": ck_parsed["youtube_cookie_count"],
        "earliest_expiry": ck_parsed["earliest_expiry"],
        "expired": ck_parsed["expired"],
    }
    items, total = await repo.list_jobs(limit=50, offset=0, sort="queue")

    initial_state: dict[str, Any] = {
        "worker": worker,
        "active_job": active_job,
        "next_job": next_job,
        "stats": stats,
        "system": system,
        "cookies": cookies_status,
        "min_free_disk_bytes": settings.min_free_disk_bytes,
    }

    return _TEMPLATES.TemplateResponse(
        request,
        "index.html",
        {
            "stats": stats,
            "worker": worker,
            "active_job": active_job,
            "next_job": next_job,
            "system": system,
            "cookies": cookies_status,
            "items": items,
            "total": total,
            "limit": 50,
            "offset": 0,
            "status_filter": "",
            "q": "",
            "ui_copy_bundle": copy_bundle(),
            "initial_state": initial_state,
        },
    )


@router.get("/ui/stats", response_class=HTMLResponse)
async def ui_stats(
    request: Request,
    status: str = "",
) -> HTMLResponse:
    repo = request.app.state.repo
    stats = await repo.get_stats()
    return _TEMPLATES.TemplateResponse(
        request,
        "partials/stats.html",
        {
            "stats": stats,
            "status_filter": status,
        },
    )


@router.get("/ui/jobs", response_class=HTMLResponse)
async def ui_jobs(
    request: Request,
    status: Literal["", "pending", "downloading", "uploading", "done", "failed"] | None = None,
    q: str | None = None,
    source_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    sort: Literal["queue", "id_asc", "id_desc", "updated_desc"] = "queue",
) -> HTMLResponse:
    repo = request.app.state.repo
    clean_status = status if status else None
    items, total = await repo.list_jobs(
        status=clean_status,
        q=q,
        source_id=source_id,
        limit=limit,
        offset=offset,
        sort=sort,
    )
    return _TEMPLATES.TemplateResponse(
        request,
        "partials/jobs_table.html",
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "status_filter": status or "",
            "q": q or "",
        },
    )


@router.get("/ui/jobs/{job_id}", response_class=HTMLResponse)
async def ui_job_detail(request: Request, job_id: int) -> HTMLResponse:
    repo = request.app.state.repo
    item = await repo.get_job(job_id)
    if item is None:
        raise AppError("NOT_FOUND", "Không tìm thấy video.", http_status=404)
    logs = await repo.get_logs(job_id, limit=50)
    return _TEMPLATES.TemplateResponse(
        request,
        "partials/job_detail.html",
        {
            "item": item,
            "logs": logs,
            "err_info": error_copy(item.get("error_code")),
        },
    )
