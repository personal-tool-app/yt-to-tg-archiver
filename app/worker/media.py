"""Media probing (ffprobe), thumbnail extraction (ffmpeg), and Telegram caption builder."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app.errors import AppError

logger = logging.getLogger(__name__)

MAX_THUMB_BYTES = 200 * 1024


@dataclass(frozen=True)
class MediaMeta:
    """Technical metadata extracted from a local media file via ffprobe."""

    duration: float
    width: int
    height: int
    codec: str
    size: int


def parse_ffprobe_json(raw: bytes | str, fallback_size: int = 0) -> MediaMeta:
    """Parse ffprobe JSON output into MediaMeta."""
    try:
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
        payload = json.loads(text)
    except Exception as exc:
        raise AppError.from_catalog("PROBE_FAILED", f"Invalid ffprobe JSON: {exc}") from exc

    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}
    if not streams:
        raise AppError.from_catalog("PROBE_FAILED", "No video stream found in file")

    stream = streams[0]
    try:
        width = int(stream.get("width") or 0)
        height = int(stream.get("height") or 0)
        codec = str(stream.get("codec_name") or "unknown")
        duration = float(fmt.get("duration") or stream.get("duration") or 0.0)
        size = int(fmt.get("size") or fallback_size or 0)
    except (TypeError, ValueError) as exc:
        raise AppError.from_catalog("PROBE_FAILED", f"Malformed ffprobe fields: {exc}") from exc

    if width <= 0 or height <= 0:
        raise AppError.from_catalog("PROBE_FAILED", "Invalid video dimensions from ffprobe")

    return MediaMeta(
        duration=max(0.0, duration),
        width=width,
        height=height,
        codec=codec,
        size=max(0, size),
    )


async def _terminate_proc(proc: asyncio.subprocess.Process | None) -> None:
    if proc is None or proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        proc.kill()
    with contextlib.suppress(Exception):
        await asyncio.shield(proc.wait())


async def probe(path: Path, timeout_sec: float = 60.0) -> MediaMeta:
    """Run ffprobe asynchronously with stdin=DEVNULL and parse stream metadata."""
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,width,height:format=duration,size",
            "-of",
            "json",
            str(path),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except asyncio.CancelledError:
        await _terminate_proc(proc)
        raise
    except TimeoutError as exc:
        await _terminate_proc(proc)
        raise AppError.from_catalog("PROBE_FAILED", "ffprobe timed out") from exc
    except OSError as exc:
        raise AppError.from_catalog("PROBE_FAILED", f"ffprobe failed to start: {exc}") from exc

    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="ignore").strip()
        raise AppError.from_catalog("PROBE_FAILED", err_msg or "ffprobe returned non-zero")

    fallback_size = await asyncio.to_thread(lambda: path.stat().st_size if path.exists() else 0)
    return parse_ffprobe_json(stdout, fallback_size=fallback_size)


def compute_thumbnail_seek(duration: float) -> float:
    """Compute safe thumbnail timestamp in seconds per TECH_STACK.md §5."""
    if duration < 2.0:
        return 0.0
    return min(max(duration * 0.1, 1.0), 60.0)


async def make_thumbnail(
    path: Path,
    duration: float,
    out_dir: Path,
    timeout_sec: float = 60.0,
) -> Path | None:
    """Extract a single JPEG thumbnail <= 320px and <= 200KB without re-encoding video."""
    thumb_path = out_dir / "thumb.jpg"
    seek = compute_thumbnail_seek(duration)
    scale_filter = "scale='if(gt(iw,ih),min(320,iw),-2)':'if(gt(iw,ih),-2,min(320,ih))'"

    for q in (5, 6, 8):
        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-nostdin",
                "-y",
                "-loglevel",
                "error",
                "-ss",
                f"{seek:.2f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                scale_filter,
                "-q:v",
                str(q),
                str(thumb_path),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
        except asyncio.CancelledError:
            await _terminate_proc(proc)
            raise
        except TimeoutError as exc:
            await _terminate_proc(proc)
            logger.warning("ffmpeg thumbnail failed: %s", exc)
            return None
        except OSError as exc:
            logger.warning("ffmpeg thumbnail failed: %s", exc)
            return None

        if proc.returncode != 0:
            err_msg = stderr.decode("utf-8", errors="ignore").strip()
            logger.warning("ffmpeg thumbnail exited %s: %s", proc.returncode, err_msg)
            return None

        size = await asyncio.to_thread(
            lambda: thumb_path.stat().st_size if thumb_path.exists() else 0
        )
        if size > 0 and size <= MAX_THUMB_BYTES:
            return thumb_path

    await asyncio.to_thread(lambda: thumb_path.unlink(missing_ok=True))
    return None


def normalize_upload_date(raw: str | None) -> str | None:
    """Convert yt-dlp YYYYMMDD upload_date into YYYY-MM-DD."""
    if not raw:
        return None
    s = raw.strip()
    if re.fullmatch(r"\d{8}", s):
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    return None


def build_caption(
    title: str | None,
    upload_date: str | None,
    channel_title: str | None,
    youtube_video_id: str,
    *,
    max_len: int = 1024,
) -> str:
    """Build plain-text Telegram caption <= 1024 chars per SRS.md §5."""
    date_str = normalize_upload_date(upload_date)
    chan_str = (channel_title or "").strip()

    meta_parts: list[str] = []
    if date_str:
        meta_parts.append(f"📅 {date_str}")
    if chan_str:
        meta_parts.append(f"📺 {chan_str}")

    footer_lines: list[str] = []
    if meta_parts:
        footer_lines.append("   ".join(meta_parts))
    footer_lines.append(f"🔗 https://www.youtube.com/watch?v={youtube_video_id}")
    footer_lines.append(f"#yt_{youtube_video_id}")
    footer = "\n".join(footer_lines)

    clean_title = (title or "").strip() or f"Video {youtube_video_id}"
    prefix = f"{clean_title}\n\n"
    full = prefix + footer
    if len(full) <= max_len:
        return full

    avail = max_len - len("\n\n") - len(footer)
    if avail <= 1:
        return footer[:max_len]
    truncated_title = clean_title[: avail - 1].rstrip() + "…"
    return f"{truncated_title}\n\n{footer}"
