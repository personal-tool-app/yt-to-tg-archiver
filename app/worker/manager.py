"""Sequential WorkerManager loop, graceful pause, circuit breaker, and cooldown."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import Settings
from app.errors import AppError
from app.events import EventBus
from app.repo import Repo
from app.worker import cleanup
from app.worker.pipeline import JobOutcome, Pipeline

logger = logging.getLogger(__name__)


def _iso_after(seconds: float) -> str:
    dt = datetime.now(UTC) + timedelta(seconds=seconds)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


class WorkerManager:
    """Single-concurrency worker coordinator managing job claims, pause, and cooldown."""

    def __init__(
        self,
        settings: Settings,
        repo: Repo,
        bus: EventBus,
        pipeline: Pipeline,
        *,
        disk_free_fn: Callable[[Path], int] = cleanup.disk_free_bytes,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.bus = bus
        self.pipeline = pipeline
        self._disk_free_fn = disk_free_fn

        self._wake = asyncio.Event()
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._job_task: asyncio.Task[JobOutcome] | None = None
        self._current_job_id: int | None = None
        self._cancel_event: threading.Event | None = None
        self._cancel_reason: str | None = None

        self.state: str = "idle"
        self._yt_blocks: int = 0
        self._next_job_at: str | None = None

    async def start(self) -> None:
        """Start the sequential worker loop, restoring persisted pause state if any."""
        paused, _ = await self.repo.is_paused()
        self.state = "paused" if paused else "idle"
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="worker-loop")

    async def stop(self, timeout_sec: float = 45.0) -> None:
        """Stop worker safely, requeueing any in-flight job without incrementing attempts."""
        self._stop.set()
        self._cancel_reason = "shutdown"
        if self._cancel_event is not None:
            self._cancel_event.set()
        if self._job_task is not None and not self._job_task.done():
            self._job_task.cancel()
        self._wake.set()
        if self._task is not None:
            with contextlib.suppress(asyncio.TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(self._task, timeout=timeout_sec)
            self._task = None

    def wake(self) -> None:
        """Wake worker loop immediately (e.g. after enqueue, retry, or resume)."""
        self._wake.set()

    async def pause(self, reason: str = "USER") -> dict[str, Any]:
        """Pause worker gracefully: active job completes before pausing."""
        await self.repo.set_paused(True, reason)
        if self._job_task is not None and not self._job_task.done():
            self.state = "pausing"
        else:
            self.state = "paused"
            self._next_job_at = None
            self._wake.set()
        return await self._publish_worker()

    async def resume(self) -> dict[str, Any]:
        """Resume worker after verifying disk space is above MIN_FREE_DISK_MB."""
        free = await asyncio.to_thread(self._disk_free_fn, self.settings.tmp_dir)
        if free < self.settings.min_free_disk_bytes:
            raise AppError(
                "LOW_DISK",
                "Ổ cứng còn quá ít, chưa thể tiếp tục.",
                http_status=409,
            )
        await self.repo.set_paused(False)
        self._yt_blocks = 0
        self.state = "busy" if self._job_task is not None and not self._job_task.done() else "idle"
        self._wake.set()
        return await self._publish_worker()

    async def auto_pause(self, reason: str) -> dict[str, Any]:
        """Persist automatic pause reason and broadcast worker event."""
        logger.warning("Worker auto-paused: %s", reason)
        await self.repo.set_paused(True, reason)
        self.state = "paused"
        self._next_job_at = None
        return await self._publish_worker()

    async def cancel_current(self, job_id: int) -> None:
        """Cancel the currently executing job if it matches job_id."""
        if self._current_job_id != job_id or self._job_task is None or self._job_task.done():
            job = await self.repo.get_job(job_id)
            if job is None:
                raise AppError("NOT_FOUND", "Không tìm thấy video.", http_status=404)
            raise AppError(
                "INVALID_TRANSITION",
                "Video này không còn đang xử lý.",
                http_status=409,
            )
        self._cancel_reason = "user"
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._job_task.cancel()

    async def snapshot(self) -> dict[str, Any]:
        """Return current worker status matching GET /api/worker."""
        paused, pause_reason = await self.repo.is_paused()
        phase_detail: str | None = None
        wait_until: str | None = None
        if self._current_job_id is not None:
            job = await self.repo.get_job(self._current_job_id)
            if job is not None:
                phase_detail = job["phase_detail"]
                wait_until = job["wait_until"]

        state = self.state
        if paused and state not in ("pausing", "paused"):
            state = "pausing" if self._job_task is not None else "paused"

        return {
            "state": state,
            "paused": paused,
            "pause_reason": pause_reason,
            "current_job_id": self._current_job_id,
            "phase_detail": phase_detail,
            "wait_until": wait_until,
            "consecutive_yt_blocks": self._yt_blocks,
            "next_job_at": self._next_job_at,
        }

    async def _publish_worker(self) -> dict[str, Any]:
        snap = await self.snapshot()
        self.bus.publish("worker", snap)
        return snap

    async def _wait_wake(self, timeout_sec: float) -> None:
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._wake.wait(), timeout=timeout_sec)

    async def _cooldown(self) -> None:
        low = float(self.settings.job_cooldown_min_sec)
        high = float(self.settings.job_cooldown_max_sec)
        delay = random.uniform(low, high) if high > 0 else 0.0  # noqa: S311
        if delay <= 0:
            return
        self._next_job_at = _iso_after(delay)
        self.state = "cooldown"
        await self._publish_worker()
        deadline = time.monotonic() + delay
        while not self._stop.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._wake.clear()
            paused, _ = await self.repo.is_paused()
            if paused:
                break
            step = min(1.0, remaining)
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=step)
                # Woken early; re-check pause/stop
                paused_now, _ = await self.repo.is_paused()
                if paused_now or self._stop.is_set():
                    break
            except TimeoutError:
                pass
        self._next_job_at = None

    async def _after_job(self, outcome: JobOutcome) -> None:
        if self._stop.is_set():
            return

        if outcome.status == "done":
            self._yt_blocks = 0
        elif outcome.error_code in ("BOT_DETECTED", "IP_BLOCKED"):
            self._yt_blocks += 1

        if outcome.auto_pause:
            await self.auto_pause(outcome.auto_pause)
            return

        if self._yt_blocks >= self.settings.yt_block_threshold:
            await self.auto_pause("YOUTUBE_BLOCKED")
            return

        paused, _ = await self.repo.is_paused()
        if paused:
            self.state = "paused"
            await self._publish_worker()
            return

        await self._cooldown()

    async def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            paused, _ = await self.repo.is_paused()
            if paused:
                if self.state != "paused":
                    self.state = "paused"
                    await self._publish_worker()
                await self._wait_wake(30.0)
                continue

            free = await asyncio.to_thread(self._disk_free_fn, self.settings.tmp_dir)
            if free < self.settings.min_free_disk_bytes:
                await self.auto_pause("LOW_DISK")
                await self._wait_wake(30.0)
                continue

            orphans = await asyncio.to_thread(cleanup.sweep_orphans, self.settings.tmp_dir, None)
            if orphans:
                logger.warning("Cleaned orphan tmp directories before claim: %s", orphans)

            job = await self.repo.claim_next_job()
            if job is None:
                if self.state != "idle":
                    self.state = "idle"
                    await self._publish_worker()
                await self._wait_wake(30.0)
                continue

            self._current_job_id = int(job["id"])
            self._cancel_event = threading.Event()
            self._cancel_reason = None
            self.state = "busy"
            await self._publish_worker()

            self._job_task = asyncio.create_task(
                self.pipeline.process_job(
                    job,
                    cancel_event=self._cancel_event,
                    cancel_reason_getter=lambda: self._cancel_reason,
                )
            )
            job_id = self._current_job_id
            outcome = JobOutcome(status="failed", error_code="UNKNOWN")
            try:
                outcome = await self._job_task
            except asyncio.CancelledError:
                current = await self.repo.get_job(job_id)
                if current is not None and current["status"] in ("downloading", "uploading"):
                    if self._stop.is_set() or self._cancel_reason == "shutdown":
                        await self.repo.requeue_active_after_interrupt(job_id)
                        outcome = JobOutcome(status="requeued")
                    else:
                        err = AppError.from_catalog("CANCELLED", "Đã dừng theo yêu cầu.")
                        await self.repo.mark_failed(job_id, err)
                        outcome = JobOutcome(status="cancelled", error_code="CANCELLED")
                    self.bus.publish("stats", await self.repo.get_stats())
                if self._stop.is_set():
                    break
            finally:
                self._job_task = None
                self._current_job_id = None
                self._cancel_event = None

            await self._after_job(outcome)
