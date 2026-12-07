"""Sequential single-job pipeline: fetch, choose, download, probe, upload, and cleanup."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings
from app.errors import AppError
from app.events import EventBus, ProgressReporter
from app.repo import Repo
from app.worker import cleanup, downloader, media
from app.worker.uploader import Uploader

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobOutcome:
    """Result summary returned by Pipeline.process_job to WorkerManager."""

    status: str
    error_code: str | None = None
    auto_pause: str | None = None


class Pipeline:
    """Orchestrates a single claimed job from download through Telegram upload and cleanup."""

    def __init__(
        self,
        settings: Settings,
        repo: Repo,
        bus: EventBus,
        uploader: Uploader,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.bus = bus
        self.uploader = uploader

    async def _publish_job_update(self, job_id: int) -> None:
        job = await self.repo.get_job(job_id)
        if job is None:
            return
        self.bus.publish(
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
                "file_size_bytes": job["file_size_bytes"],
                "error_code": job["error_code"],
                "error_message": job["error_message"],
                "telegram_link": job["telegram_link"],
                "attempts": job["attempts"],
                "next_attempt_at": job["next_attempt_at"],
            },
        )

    async def _log(self, job_id: int, level: str, message: str) -> None:
        entry = await self.repo.add_log(job_id, level, message)
        self.bus.publish(
            "log",
            {
                "job_id": job_id,
                "level": entry["level"],
                "message": entry["message"],
                "created_at": entry["created_at"],
            },
        )

    async def _handle_user_cancel(self, job_id: int) -> None:
        err = AppError.from_catalog("CANCELLED", "Đã dừng theo yêu cầu.")
        await self.repo.mark_failed(job_id, err)
        await self._log(job_id, "warn", "Đã dừng video theo yêu cầu")
        await self._publish_job_update(job_id)
        self.bus.publish("stats", await self.repo.get_stats())

    async def _handle_shutdown_interrupt(self, job_id: int) -> None:
        await self.repo.requeue_active_after_interrupt(job_id)
        await self._log(job_id, "warn", "Tạm dừng để khởi động lại hệ thống")
        await self._publish_job_update(job_id)
        self.bus.publish("stats", await self.repo.get_stats())

    async def process_job(
        self,
        job: dict[str, Any],
        *,
        cancel_event: threading.Event | None = None,
        cancel_reason_getter: Callable[[], str | None] | None = None,
    ) -> JobOutcome:
        """Process one claimed job end-to-end and always remove tmp/job_<id>/ in finally."""
        job_id = int(job["id"])
        video_id = str(job["youtube_video_id"])
        url = str(job["url"])
        work_dir = cleanup.job_dir(self.settings.tmp_dir, job_id)
        local_cancel = cancel_event or threading.Event()
        loop = asyncio.get_running_loop()
        pending_tasks: set[asyncio.Task[Any]] = set()

        def _spawn(coro: Any) -> None:
            t = loop.create_task(coro)
            pending_tasks.add(t)
            t.add_done_callback(pending_tasks.discard)

        def _on_db_flush(pct: float, speed: int | None, eta: int | None) -> None:
            _spawn(self.repo.update_progress(job_id, pct, speed, eta))

        reporter = ProgressReporter(
            job_id,
            self.bus,
            interval_sec=self.settings.sse_progress_interval_sec,
            db_flush_sec=self.settings.db_progress_flush_sec,
            on_db_flush=_on_db_flush,
        )

        def _on_log_from_thread(lvl: str, msg: str) -> None:
            _spawn(self._log(job_id, lvl, msg))

        def _on_phase_from_thread(phase: str) -> None:
            async def _upd() -> None:
                await self.repo.set_phase(job_id, phase)
                await self._publish_job_update(job_id)

            _spawn(_upd())

        try:
            await self._publish_job_update(job_id)
            self.bus.publish("stats", await self.repo.get_stats())

            orig_cookie_mtime_ns = await asyncio.to_thread(
                lambda: (
                    self.settings.cookies_file.stat().st_mtime_ns
                    if self.settings.cookies_file.is_file()
                    else None
                )
            )
            cookie_copy = await asyncio.to_thread(
                downloader.prepare_cookie_copy, self.settings.cookies_file, work_dir
            )

            await self._log(job_id, "info", "Đang đọc thông tin video")
            info = await downloader.fetch_info(
                url,
                self.settings,
                cookie_copy,
                on_log=_on_log_from_thread,
            )
            downloader.validate_info(info)

            free_bytes = await asyncio.to_thread(cleanup.disk_free_bytes, self.settings.tmp_dir)
            plan = downloader.choose_format(
                info,
                ladder=self.settings.ladder,
                max_bytes=self.settings.max_file_size_bytes,
                free_bytes=free_bytes,
                safety_bytes=self.settings.disk_safety_bytes,
            )

            title = str(info.get("title") or job.get("title") or f"Video {video_id}")
            channel_title = info.get("channel") or info.get("uploader") or job.get("channel_title")
            upload_date = media.normalize_upload_date(info.get("upload_date")) or job.get(
                "upload_date"
            )
            dur_raw = info.get("duration") or job.get("duration_sec")
            duration_sec = int(dur_raw) if dur_raw else None

            await self.repo.update_job_metadata(
                job_id,
                title=title,
                channel_title=str(channel_title) if channel_title else None,
                upload_date=str(upload_date) if upload_date else None,
                duration_sec=duration_sec,
                selected_format=plan.format_id,
                selected_height=plan.height,
                estimated_size_bytes=plan.est_bytes,
                is_streamable=plan.is_streamable,
            )
            await self.repo.set_phase(job_id, None)
            await self._publish_job_update(job_id)

            await self._log(
                job_id,
                "info",
                f"Đang tải định dạng {plan.format_id} ({plan.height}p, {plan.merge_ext})",
            )
            video_path: Path = await downloader.download(
                url,
                video_id,
                plan,
                work_dir,
                self.settings,
                cookie_copy,
                on_progress=lambda done, tot: reporter.update("downloading", done, tot),
                on_phase=_on_phase_from_thread,
                on_log=_on_log_from_thread,
                cancel_event=local_cancel,
            )

            await self.repo.set_phase(job_id, "probing")
            await self._publish_job_update(job_id)
            meta = await media.probe(video_path)
            await self.repo.update_job_metadata(
                job_id,
                duration_sec=int(meta.duration) if meta.duration > 0 else duration_sec,
                width=meta.width,
                height=meta.height,
                file_size_bytes=meta.size,
            )

            await self.repo.set_phase(job_id, "thumbnail")
            await self._publish_job_update(job_id)
            thumb_path = await media.make_thumbnail(video_path, meta.duration, work_dir)
            caption = media.build_caption(
                title,
                str(upload_date) if upload_date else None,
                str(channel_title) if channel_title else None,
                video_id,
            )

            await self.repo.mark_uploading(job_id, meta.size)
            await self._publish_job_update(job_id)
            self.bus.publish("stats", await self.repo.get_stats())
            await self._log(job_id, "info", "Đang gửi lên Telegram")

            latest_job = await self.repo.get_job(job_id) or job
            upload_res = await self.uploader.upload(
                latest_job,
                video_path,
                thumb_path,
                meta,
                caption,
                lambda sent, tot: reporter.update("uploading", sent, tot),
                local_cancel.is_set,
            )

            await asyncio.to_thread(
                downloader.save_cookie_copy_back,
                cookie_copy,
                self.settings.cookies_file,
                expected_mtime_ns=orig_cookie_mtime_ns,
            )
            await asyncio.to_thread(cleanup.remove_job_dir, self.settings.tmp_dir, job_id)
            await self.repo.mark_done(
                job_id,
                upload_res.chat_id,
                upload_res.message_id,
                upload_res.link,
                file_size_bytes=meta.size,
            )
            await self._log(job_id, "info", f"Đã lưu lên Telegram: {upload_res.link}")
            await self._publish_job_update(job_id)
            self.bus.publish("stats", await self.repo.get_stats())
            return JobOutcome(status="done")

        except asyncio.CancelledError:
            local_cancel.set()
            if pending_tasks:
                await asyncio.shield(asyncio.gather(*pending_tasks, return_exceptions=True))
            current = await self.repo.get_job(job_id)
            if current is not None and current["status"] == "done":
                await self._publish_job_update(job_id)
                self.bus.publish("stats", await self.repo.get_stats())
                return JobOutcome(status="done")
            if current is None or current["status"] not in ("downloading", "uploading"):
                return JobOutcome(status=str(current["status"]) if current else "failed")
            reason = cancel_reason_getter() if cancel_reason_getter else "user"
            if reason == "shutdown":
                await asyncio.shield(self._handle_shutdown_interrupt(job_id))
                return JobOutcome(status="requeued")
            await asyncio.shield(self._handle_user_cancel(job_id))
            return JobOutcome(status="cancelled", error_code="CANCELLED")

        except AppError as exc:
            if exc.code == "TELEGRAM_AUTH":
                await self.repo.requeue_active_after_interrupt(job_id)
                await self._log(job_id, "error", exc.message)
                await self._publish_job_update(job_id)
                self.bus.publish("stats", await self.repo.get_stats())
                return JobOutcome(
                    status="requeued",
                    error_code="TELEGRAM_AUTH",
                    auto_pause="TELEGRAM_AUTH",
                )
            new_status = await self.repo.mark_retry_or_failed(job_id, exc)
            await self._log(job_id, "error", f"[{exc.code}] {exc.message}")
            await self._publish_job_update(job_id)
            self.bus.publish("stats", await self.repo.get_stats())
            return JobOutcome(
                status=new_status,
                error_code=exc.code,
                auto_pause=exc.auto_pause,
            )

        except Exception as exc:
            logger.exception("Unhandled error in pipeline for job %d", job_id)
            err = AppError.from_catalog("UNKNOWN", str(exc) or "Unhandled pipeline error")
            new_status = await self.repo.mark_retry_or_failed(job_id, err)
            await self._log(job_id, "error", f"[UNKNOWN] {err.message}")
            await self._publish_job_update(job_id)
            self.bus.publish("stats", await self.repo.get_stats())
            return JobOutcome(status=new_status, error_code="UNKNOWN")

        finally:
            if pending_tasks:
                await asyncio.shield(asyncio.gather(*pending_tasks, return_exceptions=True))
            await asyncio.shield(
                asyncio.to_thread(cleanup.remove_job_dir, self.settings.tmp_dir, job_id)
            )
