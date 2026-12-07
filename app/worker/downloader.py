"""yt-dlp metadata fetching, pure format selection, and guarded downloading."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings
from app.errors import AppError, classify_ytdlp_error
from app.worker.cleanup import disk_free_bytes

logger = logging.getLogger(__name__)

_YTDLP_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ytdlp")
_EXCLUDED_RESULT_SUFFIXES = frozenset({".part", ".ytdl", ".jpg", ".jpeg", ".png", ".webp", ".txt"})


class DownloadCancelled(Exception):
    """Internal exception raised from yt-dlp progress hook on cancel or hard guard."""

    def __init__(self, error_code: str | None = None, message: str = "Cancelled") -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class FormatPlan:
    """Selected format combination and size/container plan."""

    format_id: str
    height: int
    est_bytes: int | None
    merge_ext: str
    is_streamable: bool


def parse_rate(rate_str: str) -> int | None:
    """Parse yt-dlp rate limit strings like '4M' or '500K' into bytes/sec."""
    raw = (rate_str or "").strip().upper()
    if not raw:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMG])?B?", raw)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    mult = {"K": 1024, "M": 1024**2, "G": 1024**3}.get(unit or "", 1)
    return int(val * mult)


def _estimate_stream_bytes(fmt: dict[str, Any], duration: float) -> int | None:
    fs = fmt.get("filesize")
    if fs is not None and fs > 0:
        return int(fs)
    fsa = fmt.get("filesize_approx")
    if fsa is not None and fsa > 0:
        return int(fsa)
    tbr = fmt.get("tbr")
    if tbr and duration > 0:
        return int(float(tbr) * 1000 / 8 * float(duration))
    return None


def _check_fit(
    est: int | None,
    *,
    max_bytes: int,
    free_bytes: int,
    safety_bytes: int,
    reasons: set[str],
) -> bool:
    if est is not None and est > max_bytes:
        reasons.add("FILE_TOO_LARGE")
        return False
    if est is not None and (est * 2.1 + safety_bytes) > free_bytes:
        reasons.add("INSUFFICIENT_DISK")
        return False
    if est is None and free_bytes < (2 * max_bytes + safety_bytes):
        reasons.add("INSUFFICIENT_DISK")
        return False
    return True


def _fallback_non_h264(
    fmts: Sequence[dict[str, Any]],
    *,
    duration: float,
    max_bytes: int,
    free_bytes: int,
    safety_bytes: int,
) -> FormatPlan:
    any_audios = [
        f for f in fmts if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")
    ]
    best_audio = max(
        any_audios,
        key=lambda f: (
            1 if (f.get("abr") or 0) <= 160 else 0,
            f.get("language_preference") if f.get("language_preference") is not None else -1,
            f.get("abr") or 0,
        ),
        default=None,
    )
    any_video_only = [
        f
        for f in fmts
        if f.get("vcodec") not in (None, "none")
        and f.get("acodec") in (None, "none")
        and f.get("height")
        and int(f["height"]) <= 480
    ]
    any_prog = [
        f
        for f in fmts
        if f.get("vcodec") not in (None, "none")
        and f.get("acodec") not in (None, "none")
        and f.get("height")
        and int(f["height"]) <= 480
    ]

    reasons: set[str] = set()
    if any_video_only and best_audio:
        for v in sorted(
            any_video_only,
            key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)),
            reverse=True,
        ):
            sv = _estimate_stream_bytes(v, duration)
            sa = _estimate_stream_bytes(best_audio, duration)
            est = (sv + sa) if (sv is not None and sa is not None) else None
            if _check_fit(
                est,
                max_bytes=max_bytes,
                free_bytes=free_bytes,
                safety_bytes=safety_bytes,
                reasons=reasons,
            ):
                return FormatPlan(
                    format_id=f"{v['format_id']}+{best_audio['format_id']}",
                    height=int(v["height"]),
                    est_bytes=est,
                    merge_ext="mkv",
                    is_streamable=False,
                )

    for p in sorted(
        any_prog,
        key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)),
        reverse=True,
    ):
        est = _estimate_stream_bytes(p, duration)
        if _check_fit(
            est,
            max_bytes=max_bytes,
            free_bytes=free_bytes,
            safety_bytes=safety_bytes,
            reasons=reasons,
        ):
            return FormatPlan(
                format_id=str(p["format_id"]),
                height=int(p["height"]),
                est_bytes=est,
                merge_ext="mkv",
                is_streamable=False,
            )

    if reasons:
        code = "INSUFFICIENT_DISK" if reasons == {"INSUFFICIENT_DISK"} else "FILE_TOO_LARGE"
        raise AppError.from_catalog(code, f"Fallback format rejected: {code}")
    raise AppError.from_catalog("NO_COMPATIBLE_FORMAT", "Không có định dạng video phù hợp.")


def choose_format(
    info: dict[str, Any],
    *,
    ladder: Sequence[int],
    max_bytes: int,
    free_bytes: int,
    safety_bytes: int,
) -> FormatPlan:
    """Pure resolution-ladder format selector enforcing size and disk limits."""
    fmts: Sequence[dict[str, Any]] = info.get("formats") or []
    dur = float(info.get("duration") or 0)

    audios = [
        f
        for f in fmts
        if f.get("vcodec") == "none"
        and (f.get("acodec") or "").startswith("mp4a")
        and f.get("ext") == "m4a"
        and (f.get("abr") or 0) <= 160
    ]
    audio = max(
        audios,
        key=lambda f: (
            f.get("language_preference") if f.get("language_preference") is not None else -1,
            f.get("abr") or 0,
        ),
        default=None,
    )
    avc_v = [
        f
        for f in fmts
        if (f.get("vcodec") or "").startswith("avc1")
        and f.get("acodec") in (None, "none")
        and f.get("height")
    ]
    prog = [
        f
        for f in fmts
        if (f.get("vcodec") or "").startswith("avc1")
        and (f.get("acodec") or "").startswith("mp4a")
        and f.get("height")
    ]

    reasons: set[str] = set()
    for h in ladder:
        cands = [f for f in avc_v if int(f["height"]) <= h]
        if cands and audio:
            v = max(cands, key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)))
            sv = _estimate_stream_bytes(v, dur)
            sa = _estimate_stream_bytes(audio, dur)
            est = (sv + sa) if (sv is not None and sa is not None) else None
            fid = f"{v['format_id']}+{audio['format_id']}"
        else:
            pc = [f for f in prog if int(f["height"]) <= h]
            if not pc:
                continue
            v = max(pc, key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)))
            est = _estimate_stream_bytes(v, dur)
            fid = str(v["format_id"])

        if _check_fit(
            est,
            max_bytes=max_bytes,
            free_bytes=free_bytes,
            safety_bytes=safety_bytes,
            reasons=reasons,
        ):
            return FormatPlan(
                format_id=fid,
                height=int(v["height"]),
                est_bytes=est,
                merge_ext="mp4",
                is_streamable=True,
            )

    if reasons:
        code = "INSUFFICIENT_DISK" if reasons == {"INSUFFICIENT_DISK"} else "FILE_TOO_LARGE"
        raise AppError.from_catalog(code, f"No H.264 ladder tier fits: {code}")

    return _fallback_non_h264(
        fmts,
        duration=dur,
        max_bytes=max_bytes,
        free_bytes=free_bytes,
        safety_bytes=safety_bytes,
    )


def validate_info(info: dict[str, Any]) -> None:
    """Validate extracted metadata before choosing formats or downloading."""
    live_status = str(info.get("live_status") or "").lower()
    if bool(info.get("is_live")) or live_status in ("is_live", "is_upcoming"):
        raise AppError.from_catalog(
            "LIVE_NOT_ARCHIVABLE",
            "Video đang phát trực tiếp hoặc chưa công chiếu.",
        )
    availability = str(info.get("availability") or "").lower()
    if availability in ("private", "premium_only"):
        raise AppError.from_catalog("VIDEO_UNAVAILABLE", f"Video unavailable ({availability})")
    if availability == "needs_auth":
        raise AppError.from_catalog("AGE_RESTRICTED", "Video requires authentication")
    if availability == "subscriber_only":
        raise AppError.from_catalog("MEMBERS_ONLY", "Video is members-only")


def prepare_cookie_copy(cookies_src: Path, work_dir: Path) -> Path | None:
    """Copy cookies.txt into the per-job work directory so yt-dlp never mutates the master copy."""
    if not cookies_src.is_file():
        return None
    work_dir.mkdir(parents=True, exist_ok=True)
    dest = work_dir / "cookies.txt"
    shutil.copy2(cookies_src, dest)
    with contextlib.suppress(OSError):
        os.chmod(dest, 0o600)
    return dest


def _has_valid_youtube_cookie(raw_bytes: bytes) -> bool:
    if b"\x00" in raw_bytes:
        return False
    text = raw_bytes.decode("utf-8", errors="ignore")
    lines = text.splitlines()
    if not lines:
        return False
    header_ok = any(
        "Netscape HTTP Cookie File" in ln or "HTTP Cookie File" in ln for ln in lines[:5]
    )
    if not header_ok:
        return False
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split("\t")
        if len(parts) == 7:
            domain = parts[0].lower().lstrip(".")
            if domain.endswith("youtube.com") or domain.endswith("google.com"):
                return True
    return False


def save_cookie_copy_back(
    cookie_copy: Path | None,
    cookies_dst: Path,
    *,
    expected_mtime_ns: int | None = None,
) -> None:
    """Atomically write back updated job cookies if master was not replaced/deleted concurrently."""
    if cookie_copy is None or not cookie_copy.is_file():
        return
    if expected_mtime_ns is not None:
        if not cookies_dst.is_file():
            return
        try:
            if cookies_dst.stat().st_mtime_ns != expected_mtime_ns:
                return
        except OSError:
            return
    try:
        data = cookie_copy.read_bytes()
    except OSError:
        return
    if not _has_valid_youtube_cookie(data):
        return
    if cookies_dst.is_file():
        with contextlib.suppress(OSError):
            if cookies_dst.read_bytes() == data:
                return
    cookies_dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = cookies_dst.parent / f".cookies.tmp.{os.getpid()}"
    tmp_file.write_bytes(data)
    with contextlib.suppress(OSError):
        os.chmod(tmp_file, 0o600)
    os.replace(tmp_file, cookies_dst)
    with contextlib.suppress(OSError):
        os.chmod(cookies_dst, 0o600)


class _YtdlpLogger:
    """yt-dlp logger forwarding warnings/errors without leaking secrets."""

    def __init__(self, on_log: Callable[[str, str], None] | None = None) -> None:
        self._on_log = on_log

    def debug(self, msg: str) -> None:
        return None

    def info(self, msg: str) -> None:
        return None

    def warning(self, msg: str) -> None:
        logger.debug("yt-dlp warning: %s", msg)
        if self._on_log and msg:
            self._on_log("warn", msg)

    def error(self, msg: str) -> None:
        logger.warning("yt-dlp error: %s", msg)
        if self._on_log and msg:
            self._on_log("error", msg)


def _default_ydl_factory(opts: dict[str, Any]) -> Any:
    import yt_dlp

    return yt_dlp.YoutubeDL(opts)


def _js_runtimes_opt(settings: Settings) -> dict[str, dict[str, str]]:
    cfg = {"path": settings.js_runtime_path} if settings.js_runtime_path else {}
    return {settings.js_runtime: cfg}


def _ffmpeg_location() -> str | None:
    ff = shutil.which("ffmpeg")
    if ff:
        return str(Path(ff).parent)
    if Path("/usr/local/bin/ffmpeg").exists():
        return "/usr/local/bin"
    return None


def build_info_opts(
    settings: Settings,
    cookie_copy: Path | None,
    *,
    on_log: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Build yt-dlp options for metadata extraction only (TECH_STACK.md §4.3)."""
    opts: dict[str, Any] = {
        "skip_download": True,
        "format": None,
        "extract_flat": False,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "logger": _YtdlpLogger(on_log),
        "extractor_retries": 2,
        "socket_timeout": settings.ytdlp_socket_timeout_sec,
        "check_formats": False,
        "js_runtimes": _js_runtimes_opt(settings),
    }
    if cookie_copy is not None:
        opts["cookiefile"] = str(cookie_copy)
    return opts


def build_download_opts(
    work_dir: Path,
    plan: FormatPlan,
    settings: Settings,
    cookie_copy: Path | None,
    *,
    progress_hooks: list[Callable[[dict[str, Any]], None]],
    postprocessor_hooks: list[Callable[[dict[str, Any]], None]],
    on_log: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Build yt-dlp options for guarded video download + merge (TECH_STACK.md §4.2)."""
    opts: dict[str, Any] = {
        "format": plan.format_id,
        "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
        "merge_output_format": plan.merge_ext,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "logger": _YtdlpLogger(on_log),
        "progress_hooks": progress_hooks,
        "postprocessor_hooks": postprocessor_hooks,
        "sleep_interval": settings.ytdlp_sleep_min_sec,
        "max_sleep_interval": settings.ytdlp_sleep_max_sec,
        "sleep_interval_requests": 1,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 2,
        "file_access_retries": 2,
        "socket_timeout": settings.ytdlp_socket_timeout_sec,
        "concurrent_fragment_downloads": 1,
        "max_filesize": settings.max_file_size_bytes,
        "ratelimit": parse_rate(settings.ytdlp_rate_limit),
        "check_formats": False,
        "writethumbnail": False,
        "writeinfojson": False,
        "writesubtitles": False,
        "overwrites": True,
        "continuedl": False,
        "geo_bypass": False,
        "postprocessor_args": {
            "merger+ffmpeg_o": (
                ["-c", "copy", "-movflags", "+faststart"]
                if plan.merge_ext == "mp4"
                else ["-c", "copy"]
            )
        },
        "js_runtimes": _js_runtimes_opt(settings),
    }
    ff_loc = _ffmpeg_location()
    if ff_loc:
        opts["ffmpeg_location"] = ff_loc
    if cookie_copy is not None:
        opts["cookiefile"] = str(cookie_copy)
    return opts


async def fetch_info(
    url: str,
    settings: Settings,
    cookie_copy: Path | None = None,
    *,
    on_log: Callable[[str, str], None] | None = None,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Extract video metadata without downloading in the dedicated yt-dlp executor."""
    loop = asyncio.get_running_loop()

    def _dispatch_log(lvl: str, msg: str) -> None:
        if on_log is not None:
            loop.call_soon_threadsafe(on_log, lvl, msg)

    opts = build_info_opts(settings, cookie_copy, on_log=_dispatch_log if on_log else None)
    factory = ydl_factory or _default_ydl_factory

    def _run() -> dict[str, Any]:
        with factory(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not isinstance(info, dict):
            raise AppError.from_catalog("DOWNLOAD_FAILED", "Không đọc được thông tin video.")
        return info

    try:
        return await loop.run_in_executor(_YTDLP_EXECUTOR, _run)
    except AppError:
        raise
    except Exception as exc:
        raise classify_ytdlp_error(str(exc)) from exc


def find_downloaded_file(work_dir: Path, video_id: str) -> Path:
    """Locate merged output file via glob excluding temp/image/cookie files (EC-18)."""
    candidates = [
        p
        for p in work_dir.glob(f"{video_id}.*")
        if p.is_file() and p.suffix.lower() not in _EXCLUDED_RESULT_SUFFIXES
    ]
    if not candidates:
        raise AppError.from_catalog(
            "DOWNLOAD_FAILED",
            "Không tìm thấy tệp video hoàn chỉnh sau khi tải.",
        )
    # Prefer merged container (.mp4/.mkv) or largest file
    candidates.sort(
        key=lambda p: (
            1 if p.suffix.lower() in (".mp4", ".mkv") else 0,
            p.stat().st_size,
        ),
        reverse=True,
    )
    return candidates[0]


async def download(
    url: str,
    video_id: str,
    plan: FormatPlan,
    work_dir: Path,
    settings: Settings,
    cookie_copy: Path | None = None,
    *,
    on_progress: Callable[[int, int | None], None] | None = None,
    on_phase: Callable[[str], None] | None = None,
    on_log: Callable[[str, str], None] | None = None,
    cancel_event: threading.Event | None = None,
    disk_free_fn: Callable[[Path], int] = disk_free_bytes,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> Path:
    """Download and merge video into work_dir with size, disk, and cancel guards."""
    loop = asyncio.get_running_loop()
    factory = ydl_factory or _default_ydl_factory

    stream_done: dict[str, int] = {}
    stream_total: dict[str, int] = {}
    last_disk_check = 0.0

    def _dispatch_log(lvl: str, msg: str) -> None:
        if on_log is not None:
            loop.call_soon_threadsafe(on_log, lvl, msg)

    def _progress_hook(d: dict[str, Any]) -> None:
        nonlocal last_disk_check
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled(None, "Download cancelled")

        now = time.monotonic()
        if now - last_disk_check >= 5.0:
            last_disk_check = now
            if disk_free_fn(work_dir) < settings.disk_hard_stop_bytes:
                raise DownloadCancelled("INSUFFICIENT_DISK", "Free disk below hard stop")

        info_dict = d.get("info_dict") or {}
        key = str(info_dict.get("format_id") or d.get("filename") or "default")
        status = d.get("status")
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if total and int(total) > 0:
            stream_total[key] = int(total)

        if status == "finished":
            if key in stream_total:
                stream_done[key] = stream_total[key]
            elif d.get("downloaded_bytes") is not None:
                stream_done[key] = int(d["downloaded_bytes"])
        else:
            downloaded = int(d.get("downloaded_bytes") or 0)
            stream_done[key] = downloaded

        combined_done = sum(stream_done.values())
        if combined_done > settings.max_file_size_bytes:
            raise DownloadCancelled(
                "FILE_TOO_LARGE",
                "Tệp tải về vượt quá giới hạn kích thước cho phép.",
            )

        est_total = plan.est_bytes or (sum(stream_total.values()) if stream_total else None)
        if on_progress is not None:
            loop.call_soon_threadsafe(on_progress, combined_done, est_total)

    def _postprocessor_hook(d: dict[str, Any]) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled(None, "Download cancelled")
        if d.get("status") == "started" and on_phase is not None:
            loop.call_soon_threadsafe(on_phase, "merging")

    opts = build_download_opts(
        work_dir,
        plan,
        settings,
        cookie_copy,
        progress_hooks=[_progress_hook],
        postprocessor_hooks=[_postprocessor_hook],
        on_log=_dispatch_log if on_log else None,
    )

    def _run() -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        with factory(opts) as ydl:
            ydl.download([url])
        return find_downloaded_file(work_dir, video_id)

    try:
        return await loop.run_in_executor(_YTDLP_EXECUTOR, _run)
    except DownloadCancelled as exc:
        if exc.error_code == "FILE_TOO_LARGE":
            raise AppError.from_catalog("FILE_TOO_LARGE", str(exc)) from exc
        if exc.error_code == "INSUFFICIENT_DISK":
            raise AppError.from_catalog("INSUFFICIENT_DISK", str(exc)) from exc
        raise asyncio.CancelledError() from exc
    except AppError:
        raise
    except Exception as exc:
        raise classify_ytdlp_error(str(exc)) from exc
