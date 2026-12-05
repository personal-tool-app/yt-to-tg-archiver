"""Pydantic schemas matching DATABASE_AND_API.md §5 contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class EnqueueRequest(BaseModel):
    input: str
    channel_tabs: list[Literal["videos", "shorts", "streams"]] = Field(
        default_factory=lambda: ["videos", "shorts", "streams"]
    )
    priority: int = Field(default=0, ge=-10, le=10)


class ExistingJobOut(BaseModel):
    youtube_video_id: str
    job_id: int
    status: str


class EnqueueVideosSummary(BaseModel):
    added: int
    duplicates: int
    invalid: int
    existing: list[ExistingJobOut]


class SourceBriefOut(BaseModel):
    id: int
    kind: str
    input_url: str
    status: str


class EnqueueResponse(BaseModel):
    videos: EnqueueVideosSummary
    sources: list[SourceBriefOut]
    invalid_lines: list[str]


class JobOut(BaseModel):
    id: int
    youtube_video_id: str
    url: str
    source_id: int | None = None
    title: str | None = None
    channel_title: str | None = None
    upload_date: str | None = None
    duration_sec: int | None = None
    width: int | None = None
    height: int | None = None
    status: str
    priority: int
    attempts: int
    max_attempts: int
    next_attempt_at: str | None = None
    phase_detail: str | None = None
    wait_until: str | None = None
    progress_percent: float
    speed_bps: int | None = None
    eta_sec: int | None = None
    selected_format: str | None = None
    selected_height: int | None = None
    estimated_size_bytes: int | None = None
    file_size_bytes: int | None = None
    is_streamable: bool
    error_code: str | None = None
    error_message: str | None = None
    telegram_chat_id: int | None = None
    telegram_message_id: int | None = None
    telegram_link: str | None = None
    created_at: str
    updated_at: str
    started_at: str | None = None
    finished_at: str | None = None


class JobLogOut(BaseModel):
    id: int
    level: str
    message: str
    created_at: str


class JobDetailOut(JobOut):
    logs: list[JobLogOut]


class JobsListOut(BaseModel):
    items: list[JobOut]
    total: int
    limit: int
    offset: int


class RetryJobOut(BaseModel):
    id: int
    status: str


class RetryAllOut(BaseModel):
    retried: int


class CancelJobOut(BaseModel):
    id: int
    cancelling: bool


class BulkDeleteOut(BaseModel):
    deleted: int


class StatsOut(BaseModel):
    total: int
    pending: int
    downloading: int
    uploading: int
    done: int
    failed: int
    done_bytes: int
    done_duration_sec: int


class WorkerOut(BaseModel):
    state: str
    paused: bool
    pause_reason: str | None = None
    current_job_id: int | None = None
    phase_detail: str | None = None
    wait_until: str | None = None
    consecutive_yt_blocks: int
    next_job_at: str | None = None


class JsRuntimeOut(BaseModel):
    name: str
    available: bool
    version: str | None = None


class SystemOut(BaseModel):
    disk_free_bytes: int
    disk_total_bytes: int
    tmp_used_bytes: int
    rss_bytes: int
    load1: float
    ytdlp_version: str
    js_runtime: JsRuntimeOut
    ffmpeg_available: bool
    cryptg: bool
    upload_backend: str
    telegram_connected: bool
    uptime_sec: int


class CookiesStatusOut(BaseModel):
    exists: bool
    size_bytes: int
    updated_at: str | None = None
    youtube_cookie_count: int
    earliest_expiry: str | None = None
    expired: bool


class SourceOut(BaseModel):
    id: int
    kind: str
    input_url: str
    title: str | None = None
    status: str
    total_found: int
    added: int
    duplicates: int
    invalid: int
    error_message: str | None = None
    created_at: str
    finished_at: str | None = None
