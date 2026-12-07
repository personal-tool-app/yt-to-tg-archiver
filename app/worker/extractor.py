"""Background flat-playlist extraction for YouTube channels and playlists."""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.config import Settings
from app.db import utcnow_iso
from app.events import EventBus
from app.repo import Repo
from app.worker.downloader import prepare_cookie_copy

logger = logging.getLogger(__name__)

_EXTRACT_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="extract")
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_BATCH_SIZE = 200


def _default_ydl_factory(opts: dict[str, Any]) -> Any:
    import yt_dlp

    return yt_dlp.YoutubeDL(opts)


def build_extract_opts(
    settings: Settings,
    *,
    cookie_copy: Path | None = None,
) -> dict[str, Any]:
    """Build yt-dlp flat extraction options per TECH_STACK.md §4.4."""
    cfg = {"path": settings.js_runtime_path} if settings.js_runtime_path else {}
    opts: dict[str, Any] = {
        "extract_flat": "in_playlist",
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "sleep_interval_requests": 1,
        "ignoreerrors": "only_download",
        "socket_timeout": settings.ytdlp_socket_timeout_sec,
        "js_runtimes": {settings.js_runtime: cfg},
    }
    if cookie_copy is not None and cookie_copy.is_file():
        opts["cookiefile"] = str(cookie_copy)
    elif cookie_copy is None and settings.cookies_file.is_file():
        opts["cookiefile"] = str(settings.cookies_file)
    return opts


def _extract_entries_from_info(
    info: dict[str, Any] | None,
    seen_ids: set[str],
) -> tuple[str | None, list[dict[str, Any]]]:
    if not isinstance(info, dict):
        return None, []
    source_title = info.get("channel") or info.get("uploader") or info.get("title")
    raw_entries = info.get("entries") or []
    items: list[dict[str, Any]] = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        ie_key = entry.get("ie_key")
        if ie_key is not None and str(ie_key).lower() != "youtube":
            continue
        vid = str(entry.get("id") or "")
        if not _VIDEO_ID_RE.fullmatch(vid) or vid in seen_ids:
            continue
        seen_ids.add(vid)
        dur = entry.get("duration")
        items.append(
            {
                "youtube_video_id": vid,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "title": entry.get("title"),
                "channel_title": entry.get("channel") or entry.get("uploader") or source_title,
                "duration_sec": int(dur) if isinstance(dur, (int, float)) and dur > 0 else None,
            }
        )
    return str(source_title) if source_title else None, items


async def resolve_source(
    source_id: int,
    url: str,
    kind: str,
    tabs: Sequence[str],
    settings: Settings,
    repo: Repo,
    bus: EventBus,
    *,
    priority: int = 0,
    wake_fn: Callable[[], None] | None = None,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> None:
    """Resolve channel/playlist URL in background and enqueue batches of 200 videos."""
    loop = asyncio.get_running_loop()
    factory = ydl_factory or _default_ydl_factory
    work_dir = settings.tmp_dir / f"source_{source_id}"
    cookie_copy = await asyncio.to_thread(prepare_cookie_copy, settings.cookies_file, work_dir)
    opts = await asyncio.to_thread(build_extract_opts, settings, cookie_copy=cookie_copy)

    target_urls = [f"{url.rstrip('/')}/{tab}" for tab in tabs] if kind == "channel" else [url]

    seen_ids: set[str] = set()
    source_title: str | None = None
    total_found = 0
    total_added = 0
    total_dups = 0
    any_succeeded = False
    last_error: str | None = None

    def _extract_sync(target_url: str) -> dict[str, Any] | None:
        with factory(opts) as ydl:
            res = ydl.extract_info(target_url, download=False)
            return res if isinstance(res, dict) else None

    try:
        for target_url in target_urls:
            try:
                info = await loop.run_in_executor(_EXTRACT_EXECUTOR, _extract_sync, target_url)
                if info is None:
                    logger.warning("Empty extraction result for tab/url %s", target_url)
                    continue
                any_succeeded = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = str(exc)
                logger.warning("Skipping tab/url %s due to extraction error: %s", target_url, exc)
                continue

            tab_title, entries = _extract_entries_from_info(info, seen_ids)
            if not source_title and tab_title:
                source_title = tab_title
            total_found += len(entries)

            for idx in range(0, len(entries), _BATCH_SIZE):
                batch = entries[idx : idx + _BATCH_SIZE]
                added, dups, _ = await repo.enqueue_videos(
                    batch, source_id=source_id, priority=priority
                )
                total_added += added
                total_dups += dups
                await repo.update_source(
                    source_id,
                    title=source_title,
                    total_found=total_found,
                    added=total_added,
                    duplicates=total_dups,
                )
                bus.publish(
                    "source_update",
                    {
                        "id": source_id,
                        "status": "resolving",
                        "total_found": total_found,
                        "added": total_added,
                        "duplicates": total_dups,
                        "error_message": None,
                    },
                )
                if added > 0:
                    bus.publish("stats", await repo.get_stats())
                    if wake_fn is not None:
                        wake_fn()

        finished_ts = utcnow_iso()
        if any_succeeded:
            await repo.update_source(
                source_id,
                status="ready",
                title=source_title,
                total_found=total_found,
                added=total_added,
                duplicates=total_dups,
                clear_error=True,
                finished_at=finished_ts,
            )
            bus.publish(
                "source_update",
                {
                    "id": source_id,
                    "status": "ready",
                    "total_found": total_found,
                    "added": total_added,
                    "duplicates": total_dups,
                    "error_message": None,
                },
            )
        else:
            err_msg = (last_error or "Không thể trích xuất danh sách video.")[:1000]
            await repo.update_source(
                source_id,
                status="failed",
                error_message=err_msg,
                finished_at=finished_ts,
            )
            bus.publish(
                "source_update",
                {
                    "id": source_id,
                    "status": "failed",
                    "total_found": total_found,
                    "added": total_added,
                    "duplicates": total_dups,
                    "error_message": err_msg,
                },
            )
    except asyncio.CancelledError:
        logger.info("Source extraction %d cancelled", source_id)
        await asyncio.shield(
            repo.update_source(
                source_id,
                status="failed",
                error_message="Đã hủy khi hệ thống khởi động lại.",
                finished_at=utcnow_iso(),
            )
        )
        raise
    except Exception as exc:
        logger.exception("Unexpected error resolving source %d", source_id)
        err_msg = str(exc)[:1000]
        await repo.update_source(
            source_id,
            status="failed",
            error_message=err_msg,
            finished_at=utcnow_iso(),
        )
        bus.publish(
            "source_update",
            {
                "id": source_id,
                "status": "failed",
                "total_found": total_found,
                "added": total_added,
                "duplicates": total_dups,
                "error_message": err_msg,
            },
        )
    finally:
        await asyncio.shield(asyncio.to_thread(lambda: shutil.rmtree(work_dir, ignore_errors=True)))
