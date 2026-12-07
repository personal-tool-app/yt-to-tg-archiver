"""SQLite repository layer — all application SQL queries reside in this module."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import aiosqlite

from app.db import transaction, utcnow_iso
from app.errors import ERROR_CATALOG, AppError

ACTIVE_STATUSES = frozenset({"downloading", "uploading"})
DELETABLE_BULK_STATUSES = frozenset({"done", "failed", "pending"})
VALID_PHASES = frozenset({"extracting", "merging", "probing", "thumbnail", "flood_wait"})
VALID_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"downloading"}),
    "downloading": frozenset({"uploading", "pending", "failed"}),
    "uploading": frozenset({"done", "pending", "failed"}),
    "failed": frozenset({"pending"}),
    "done": frozenset(),
}

SORT_ORDER_SQL: dict[str, str] = {
    "queue": (
        "ORDER BY CASE status WHEN 'downloading' THEN 0 WHEN 'uploading' THEN 1 "
        "WHEN 'pending' THEN 2 WHEN 'failed' THEN 3 ELSE 4 END, "
        "CASE WHEN status = 'done' THEN NULL ELSE priority END DESC, "
        "CASE WHEN status = 'done' THEN finished_at END DESC, id ASC"
    ),
    "id_asc": "ORDER BY id ASC",
    "id_desc": "ORDER BY id DESC",
    "updated_desc": "ORDER BY updated_at DESC, id DESC",
}

_LIST_JOBS_SELECT_PREFIX = """
SELECT * FROM jobs
WHERE (? IS NULL OR status = ?)
  AND (? IS NULL OR source_id = ?)
  AND (? IS NULL OR youtube_video_id = ? OR title LIKE '%' || ? || '%' ESCAPE '\\')
"""


def _row_to_dict(row: aiosqlite.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def _row_to_job(row: aiosqlite.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    data["is_streamable"] = bool(data.get("is_streamable", 1))
    return data


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _format_iso(dt: datetime) -> str:
    utc_dt = dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc_dt.microsecond // 1000:03d}Z"


def _assert_transition(current: str, target: str) -> None:
    allowed = VALID_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise AppError(
            "INVALID_TRANSITION",
            f"Không thể chuyển trạng thái từ '{current}' sang '{target}'.",
            http_status=409,
        )


class Repo:
    """Async repository encapsulating all SQLite reads and writes."""

    def __init__(
        self,
        conn: aiosqlite.Connection,
        *,
        max_attempts_default: int = 3,
        backoff_base_sec: int = 60,
        backoff_max_sec: int = 1800,
    ) -> None:
        self.conn = conn
        self.max_attempts_default = max_attempts_default
        self.backoff_base_sec = backoff_base_sec
        self.backoff_max_sec = backoff_max_sec

    # ------------------------------------------------------------------
    # Sources
    # ------------------------------------------------------------------

    async def create_source(
        self,
        *,
        kind: str,
        input_url: str,
        status: str = "resolving",
        title: str | None = None,
        total_found: int = 0,
        added: int = 0,
        duplicates: int = 0,
        invalid: int = 0,
        error_message: str | None = None,
        finished_at: str | None = None,
    ) -> dict[str, Any]:
        now = utcnow_iso()
        async with transaction(self.conn):
            cur = await self.conn.execute(
                """
                INSERT INTO sources (
                    kind, input_url, title, status, total_found, added,
                    duplicates, invalid, error_message, created_at, finished_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    kind,
                    input_url[:500],
                    title,
                    status,
                    total_found,
                    added,
                    duplicates,
                    invalid,
                    error_message[:1000] if error_message else None,
                    now,
                    finished_at,
                ),
            )
            source_id = cur.lastrowid
        row = await self.get_source(int(source_id))
        assert row is not None
        return row

    async def update_source(
        self,
        source_id: int,
        *,
        status: str | None = None,
        title: str | None = None,
        total_found: int | None = None,
        added: int | None = None,
        duplicates: int | None = None,
        invalid: int | None = None,
        error_message: str | None = None,
        clear_error: bool = False,
        finished_at: str | None = None,
    ) -> dict[str, Any] | None:
        async with transaction(self.conn):
            await self.conn.execute(
                """
                UPDATE sources
                SET status        = COALESCE(?, status),
                    title         = COALESCE(?, title),
                    total_found   = COALESCE(?, total_found),
                    added         = COALESCE(?, added),
                    duplicates    = COALESCE(?, duplicates),
                    invalid       = COALESCE(?, invalid),
                    error_message = CASE WHEN ? = 1 THEN NULL
                                         WHEN ? IS NOT NULL THEN ?
                                         ELSE error_message END,
                    finished_at   = COALESCE(?, finished_at)
                WHERE id = ?
                """,
                (
                    status,
                    title,
                    total_found,
                    added,
                    duplicates,
                    invalid,
                    1 if clear_error else 0,
                    error_message[:1000] if error_message else None,
                    error_message[:1000] if error_message else None,
                    finished_at,
                    source_id,
                ),
            )
        return await self.get_source(source_id)

    async def get_source(self, source_id: int) -> dict[str, Any] | None:
        async with self.conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)) as cur:
            return _row_to_dict(await cur.fetchone())

    # ------------------------------------------------------------------
    # Enqueue & Query Jobs
    # ------------------------------------------------------------------

    async def enqueue_videos(
        self,
        items: Sequence[dict[str, Any]],
        *,
        source_id: int | None = None,
        priority: int = 0,
    ) -> tuple[int, int, list[dict[str, Any]]]:
        added = 0
        duplicates = 0
        existing: list[dict[str, Any]] = []
        now = utcnow_iso()

        async with transaction(self.conn):
            for item in items:
                vid = str(item["youtube_video_id"])
                url = str(item["url"])
                title = item.get("title")
                channel_title = item.get("channel_title")
                duration_sec = item.get("duration_sec")
                upload_date = item.get("upload_date")
                max_attempts = int(item.get("max_attempts") or self.max_attempts_default)
                cur = await self.conn.execute(
                    """
                    INSERT INTO jobs (
                        youtube_video_id, url, source_id, title, channel_title,
                        upload_date, duration_sec, priority, max_attempts,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(youtube_video_id) DO NOTHING
                    """,
                    (
                        vid,
                        url,
                        source_id,
                        title,
                        channel_title,
                        upload_date,
                        duration_sec,
                        priority,
                        max_attempts,
                        now,
                        now,
                    ),
                )
                if cur.rowcount == 1:
                    added += 1
                else:
                    duplicates += 1
                    async with self.conn.execute(
                        "SELECT id, youtube_video_id, status FROM jobs WHERE youtube_video_id = ?",
                        (vid,),
                    ) as sel:
                        row = await sel.fetchone()
                    if row is not None:
                        existing.append(
                            {
                                "youtube_video_id": row["youtube_video_id"],
                                "job_id": int(row["id"]),
                                "status": row["status"],
                            }
                        )
        return added, duplicates, existing

    async def list_jobs(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        source_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
        sort: str = "queue",
    ) -> tuple[list[dict[str, Any]], int]:
        order_sql = SORT_ORDER_SQL.get(sort, SORT_ORDER_SQL["queue"])
        q_clean = q.strip() if q and q.strip() else None
        q_escaped = _escape_like(q_clean) if q_clean else None
        status_clean = status if status else None

        count_sql = """
            SELECT COUNT(*) AS n FROM jobs
            WHERE (? IS NULL OR status = ?)
              AND (? IS NULL OR source_id = ?)
              AND (? IS NULL OR youtube_video_id = ? OR title LIKE '%' || ? || '%' ESCAPE '\\')
        """
        params_where = (
            status_clean,
            status_clean,
            source_id,
            source_id,
            q_clean,
            q_clean,
            q_escaped,
        )
        async with self.conn.execute(count_sql, params_where) as cur:
            total = int((await cur.fetchone())[0])

        query_sql = _LIST_JOBS_SELECT_PREFIX + order_sql + " LIMIT ? OFFSET ?"
        async with self.conn.execute(query_sql, (*params_where, limit, offset)) as cur:
            rows = await cur.fetchall()
        items = [_row_to_job(r) for r in rows if r is not None]
        return [i for i in items if i is not None], total

    async def get_job(self, job_id: int) -> dict[str, Any] | None:
        async with self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)) as cur:
            return _row_to_job(await cur.fetchone())

    async def get_active_job(self) -> dict[str, Any] | None:
        async with self.conn.execute(
            """
            SELECT * FROM jobs
            WHERE status IN ('downloading', 'uploading')
            ORDER BY id ASC LIMIT 1
            """
        ) as cur:
            return _row_to_job(await cur.fetchone())

    async def get_next_pending_preview(self) -> dict[str, Any] | None:
        async with self.conn.execute(
            """
            SELECT id, youtube_video_id, title FROM jobs
            WHERE status = 'pending'
            ORDER BY priority DESC, id ASC
            LIMIT 1
            """
        ) as cur:
            return _row_to_dict(await cur.fetchone())

    async def get_stats(self) -> dict[str, int]:
        counts = {"pending": 0, "downloading": 0, "uploading": 0, "done": 0, "failed": 0}
        async with self.conn.execute(
            "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
        ) as cur:
            for row in await cur.fetchall():
                st = str(row["status"])
                if st in counts:
                    counts[st] = int(row["n"])
        async with self.conn.execute(
            """
            SELECT COALESCE(SUM(file_size_bytes), 0) AS bytes,
                   COALESCE(SUM(duration_sec), 0) AS secs
            FROM jobs WHERE status = 'done'
            """
        ) as cur:
            agg = await cur.fetchone()
        total = sum(counts.values())
        return {
            "total": total,
            **counts,
            "done_bytes": int(agg["bytes"]) if agg else 0,
            "done_duration_sec": int(agg["secs"]) if agg else 0,
        }

    # ------------------------------------------------------------------
    # Logs & App State
    # ------------------------------------------------------------------

    async def add_log(self, job_id: int, level: str, message: str) -> dict[str, Any]:
        now = utcnow_iso()
        clean_msg = message[:2000]
        async with transaction(self.conn):
            cur = await self.conn.execute(
                "INSERT INTO job_logs (job_id, level, message, created_at) VALUES (?, ?, ?, ?)",
                (job_id, level, clean_msg, now),
            )
            log_id = int(cur.lastrowid)
            await self.conn.execute(
                """
                DELETE FROM job_logs
                WHERE job_id = ?
                  AND id NOT IN (
                    SELECT id FROM job_logs WHERE job_id = ? ORDER BY id DESC LIMIT 200
                  )
                """,
                (job_id, job_id),
            )
        return {
            "id": log_id,
            "job_id": job_id,
            "level": level,
            "message": clean_msg,
            "created_at": now,
        }

    async def get_logs(self, job_id: int, limit: int = 50) -> list[dict[str, Any]]:
        async with self.conn.execute(
            """
            SELECT id, level, message, created_at FROM job_logs
            WHERE job_id = ? ORDER BY id DESC LIMIT ?
            """,
            (job_id, limit),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def prune_logs(self, days: int = 30) -> int:
        cutoff = _format_iso(datetime.now(UTC) - timedelta(days=days))
        async with transaction(self.conn):
            cur = await self.conn.execute("DELETE FROM job_logs WHERE created_at < ?", (cutoff,))
            return int(cur.rowcount)

    async def get_state(self, key: str) -> str | None:
        async with self.conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return str(row["value"]) if row is not None else None

    async def set_state(self, key: str, value: str) -> None:
        now = utcnow_iso()
        async with transaction(self.conn):
            await self.conn.execute(
                """
                INSERT INTO app_state(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE
                SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )

    async def is_paused(self) -> tuple[bool, str | None]:
        paused_raw = await self.get_state("worker_paused")
        reason_raw = await self.get_state("pause_reason")
        paused = paused_raw == "1"
        reason = reason_raw if paused and reason_raw else None
        return paused, reason

    async def set_paused(self, paused: bool, reason: str = "") -> None:
        now = utcnow_iso()
        paused_val = "1" if paused else "0"
        reason_val = reason if paused else ""
        async with transaction(self.conn):
            await self.conn.execute(
                """
                INSERT INTO app_state(key, value, updated_at) VALUES ('worker_paused', ?, ?)
                ON CONFLICT(key) DO UPDATE
                SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (paused_val, now),
            )
            await self.conn.execute(
                """
                INSERT INTO app_state(key, value, updated_at) VALUES ('pause_reason', ?, ?)
                ON CONFLICT(key) DO UPDATE
                SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (reason_val, now),
            )

    # ------------------------------------------------------------------
    # Worker Lifecycle & State Transitions
    # ------------------------------------------------------------------

    async def count_active(self) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('downloading', 'uploading')"
        ) as cur:
            return int((await cur.fetchone())[0])

    async def claim_next_job(self, now: str | None = None) -> dict[str, Any] | None:
        now_ts = now or utcnow_iso()
        async with transaction(self.conn):
            if await self.count_active() > 0:
                return None
            async with self.conn.execute(
                """
                SELECT id FROM jobs
                WHERE status = 'pending' AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
                ORDER BY priority DESC, id ASC
                LIMIT 1
                """,
                (now_ts,),
            ) as cur:
                cand = await cur.fetchone()
            if cand is None:
                return None
            job_id = int(cand["id"])
            upd = await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'downloading',
                    attempts         = attempts + 1,
                    started_at       = ?,
                    phase_detail     = 'extracting',
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    error_code       = NULL,
                    error_message    = NULL,
                    next_attempt_at  = NULL,
                    updated_at       = ?
                WHERE id = ? AND status = 'pending'
                """,
                (now_ts, now_ts, job_id),
            )
            if upd.rowcount != 1:
                return None
        return await self.get_job(job_id)

    async def set_phase(
        self,
        job_id: int,
        phase_detail: str | None,
        wait_until: str | None = None,
    ) -> None:
        if phase_detail is not None and phase_detail not in VALID_PHASES:
            raise AppError("VALIDATION_ERROR", f"Invalid phase_detail: {phase_detail}")
        now = utcnow_iso()
        async with transaction(self.conn):
            await self.conn.execute(
                "UPDATE jobs SET phase_detail = ?, wait_until = ?, updated_at = ? WHERE id = ?",
                (phase_detail, wait_until, now, job_id),
            )

    async def update_progress(
        self,
        job_id: int,
        percent: float,
        speed_bps: int | None,
        eta_sec: int | None,
    ) -> None:
        clamped = max(0.0, min(100.0, float(percent)))
        now = utcnow_iso()
        async with transaction(self.conn):
            await self.conn.execute(
                """
                UPDATE jobs
                SET progress_percent = ?, speed_bps = ?, eta_sec = ?, updated_at = ?
                WHERE id = ? AND status IN ('downloading', 'uploading')
                """,
                (clamped, speed_bps, eta_sec, now, job_id),
            )

    async def update_job_metadata(
        self,
        job_id: int,
        *,
        title: str | None = None,
        channel_title: str | None = None,
        upload_date: str | None = None,
        duration_sec: int | None = None,
        width: int | None = None,
        height: int | None = None,
        selected_format: str | None = None,
        selected_height: int | None = None,
        estimated_size_bytes: int | None = None,
        file_size_bytes: int | None = None,
        is_streamable: bool | None = None,
    ) -> None:
        now = utcnow_iso()
        stream_int = (1 if is_streamable else 0) if is_streamable is not None else None
        async with transaction(self.conn):
            await self.conn.execute(
                """
                UPDATE jobs
                SET title                = COALESCE(?, title),
                    channel_title        = COALESCE(?, channel_title),
                    upload_date          = COALESCE(?, upload_date),
                    duration_sec         = COALESCE(?, duration_sec),
                    width                = COALESCE(?, width),
                    height               = COALESCE(?, height),
                    selected_format      = COALESCE(?, selected_format),
                    selected_height      = COALESCE(?, selected_height),
                    estimated_size_bytes = COALESCE(?, estimated_size_bytes),
                    file_size_bytes      = COALESCE(?, file_size_bytes),
                    is_streamable        = COALESCE(?, is_streamable),
                    updated_at           = ?
                WHERE id = ?
                """,
                (
                    title,
                    channel_title,
                    upload_date,
                    duration_sec,
                    width,
                    height,
                    selected_format,
                    selected_height,
                    estimated_size_bytes,
                    file_size_bytes,
                    stream_int,
                    now,
                    job_id,
                ),
            )

    async def mark_uploading(self, job_id: int, file_size_bytes: int) -> None:
        now = utcnow_iso()
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy job.", http_status=404)
            _assert_transition(job["status"], "uploading")
            await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'uploading',
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    file_size_bytes  = ?,
                    updated_at       = ?
                WHERE id = ? AND status = 'downloading'
                """,
                (file_size_bytes, now, job_id),
            )

    async def mark_done(
        self,
        job_id: int,
        chat_id: int,
        message_id: int,
        link: str,
        *,
        file_size_bytes: int | None = None,
        now: str | None = None,
    ) -> None:
        now_ts = now or utcnow_iso()
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy job.", http_status=404)
            _assert_transition(job["status"], "done")
            await self.conn.execute(
                """
                UPDATE jobs
                SET status              = 'done',
                    phase_detail        = NULL,
                    wait_until          = NULL,
                    progress_percent    = 100,
                    speed_bps           = NULL,
                    eta_sec             = NULL,
                    error_code          = NULL,
                    error_message       = NULL,
                    next_attempt_at     = NULL,
                    telegram_chat_id    = ?,
                    telegram_message_id = ?,
                    telegram_link       = ?,
                    file_size_bytes     = COALESCE(?, file_size_bytes),
                    finished_at         = ?,
                    updated_at          = ?
                WHERE id = ? AND status = 'uploading'
                """,
                (chat_id, message_id, link, file_size_bytes, now_ts, now_ts, job_id),
            )

    async def mark_retry_or_failed(
        self,
        job_id: int,
        error: AppError,
        *,
        now: str | None = None,
    ) -> str:
        now_ts = now or utcnow_iso()
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy job.", http_status=404)
            attempts = int(job["attempts"])
            max_attempts = int(job["max_attempts"])
            spec = ERROR_CATALOG.get(error.code)
            if spec and spec.max_retries_override is not None:
                max_attempts = min(max_attempts, 1 + spec.max_retries_override)

            if error.retryable and attempts < max_attempts:
                _assert_transition(job["status"], "pending")
                delay_sec = min(
                    self.backoff_base_sec * (2 ** max(attempts - 1, 0)),
                    self.backoff_max_sec,
                )
                next_at = _format_iso(_parse_iso(now_ts) + timedelta(seconds=delay_sec))
                await self.conn.execute(
                    """
                    UPDATE jobs
                    SET status           = 'pending',
                        phase_detail     = NULL,
                        wait_until       = NULL,
                        progress_percent = 0,
                        speed_bps        = NULL,
                        eta_sec          = NULL,
                        error_code       = ?,
                        error_message    = ?,
                        next_attempt_at  = ?,
                        updated_at       = ?
                    WHERE id = ?
                    """,
                    (error.code, error.message[:1000], next_at, now_ts, job_id),
                )
                return "pending"

            _assert_transition(job["status"], "failed")
            await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'failed',
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    error_code       = ?,
                    error_message    = ?,
                    next_attempt_at  = NULL,
                    finished_at      = ?,
                    updated_at       = ?
                WHERE id = ?
                """,
                (error.code, error.message[:1000], now_ts, now_ts, job_id),
            )
            return "failed"

    async def mark_failed(
        self,
        job_id: int,
        error: AppError,
        *,
        now: str | None = None,
    ) -> None:
        now_ts = now or utcnow_iso()
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy job.", http_status=404)
            _assert_transition(job["status"], "failed")
            await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'failed',
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    error_code       = ?,
                    error_message    = ?,
                    next_attempt_at  = NULL,
                    finished_at      = ?,
                    updated_at       = ?
                WHERE id = ?
                """,
                (error.code, error.message[:1000], now_ts, now_ts, job_id),
            )

    async def requeue_active_after_interrupt(self, job_id: int) -> None:
        now = utcnow_iso()
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy job.", http_status=404)
            _assert_transition(job["status"], "pending")
            await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'pending',
                    attempts         = MAX(attempts - 1, 0),
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    updated_at       = ?
                WHERE id = ? AND status IN ('downloading', 'uploading')
                """,
                (now, job_id),
            )

    async def retry_job(self, job_id: int) -> dict[str, Any]:
        now = utcnow_iso()
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy video.", http_status=404)
            if job["status"] != "failed":
                raise AppError(
                    "INVALID_TRANSITION",
                    f"Chỉ có thể thử lại video ở trạng thái lỗi (hiện tại: '{job['status']}').",
                    http_status=409,
                )
            _assert_transition(job["status"], "pending")
            await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'pending',
                    attempts         = 0,
                    error_code       = NULL,
                    error_message    = NULL,
                    next_attempt_at  = NULL,
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    finished_at      = NULL,
                    updated_at       = ?
                WHERE id = ? AND status = 'failed'
                """,
                (now, job_id),
            )
        updated = await self.get_job(job_id)
        assert updated is not None
        return updated

    async def retry_all_failed(self) -> int:
        now = utcnow_iso()
        async with transaction(self.conn):
            cur = await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'pending',
                    attempts         = 0,
                    error_code       = NULL,
                    error_message    = NULL,
                    next_attempt_at  = NULL,
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    progress_percent = 0,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    finished_at      = NULL,
                    updated_at       = ?
                WHERE status = 'failed'
                """,
                (now,),
            )
            return int(cur.rowcount)

    async def delete_job(self, job_id: int) -> None:
        async with transaction(self.conn):
            job = await self.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy video.", http_status=404)
            if job["status"] in ACTIVE_STATUSES:
                raise AppError(
                    "JOB_ACTIVE",
                    "Video đang xử lý, hãy dừng video trước khi xóa.",
                    http_status=409,
                )
            await self.conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))

    async def delete_bulk(self, status: str) -> int:
        if status in ACTIVE_STATUSES:
            raise AppError(
                "JOB_ACTIVE",
                "Không thể xóa hàng loạt video đang xử lý.",
                http_status=409,
            )
        if status not in DELETABLE_BULK_STATUSES:
            raise AppError(
                "VALIDATION_ERROR",
                "Trạng thái xóa phải là done, failed hoặc pending.",
                http_status=400,
            )
        async with transaction(self.conn):
            cur = await self.conn.execute("DELETE FROM jobs WHERE status = ?", (status,))
            return int(cur.rowcount)

    async def recover_jobs(self) -> int:
        now = utcnow_iso()
        async with transaction(self.conn):
            async with self.conn.execute(
                "SELECT id FROM jobs WHERE status IN ('downloading', 'uploading')"
            ) as cur:
                rows = await cur.fetchall()
            if not rows:
                return 0
            ids = [int(r["id"]) for r in rows]
            await self.conn.execute(
                """
                UPDATE jobs
                SET status           = 'pending',
                    phase_detail     = NULL,
                    wait_until       = NULL,
                    speed_bps        = NULL,
                    eta_sec          = NULL,
                    progress_percent = 0,
                    attempts         = MAX(attempts - 1, 0),
                    updated_at       = ?
                WHERE status IN ('downloading', 'uploading')
                """,
                (now,),
            )
            for jid in ids:
                await self.conn.execute(
                    """
                    INSERT INTO job_logs (job_id, level, message, created_at)
                    VALUES (?, 'warn', ?, ?)
                    """,
                    (jid, "Phục hồi sau restart", now),
                )
            return len(ids)
