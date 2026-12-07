"""System metrics, binary checks, and runtime diagnostics without psutil."""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from app.config import Settings
from app.db import utcnow_iso
from app.worker.cleanup import disk_free_bytes, disk_total_bytes, tmp_used_bytes


def get_rss_bytes() -> int:
    """Return current process Resident Set Size in bytes."""
    status_file = Path("/proc/self/status")
    if status_file.exists():
        try:
            text = status_file.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"^VmRSS:\s+(\d+)\s+kB", text, flags=re.MULTILINE)
            if m:
                return int(m.group(1)) * 1024
        except OSError:
            pass

    if sys.platform == "win32":
        try:

            class _ProcessMemoryCounters(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            handle = ctypes.windll.kernel32.GetCurrentProcess()  # type: ignore[attr-defined]
            ok = ctypes.windll.psapi.GetProcessMemoryInfo(  # type: ignore[attr-defined]
                handle, ctypes.byref(counters), counters.cb
            )
            if ok:
                return int(counters.WorkingSetSize)
        except Exception:
            return 0
    return 0


def get_load1() -> float:
    """Return 1-minute system load average (0.0 on platforms without getloadavg)."""
    if hasattr(os, "getloadavg"):
        try:
            return round(float(os.getloadavg()[0]), 2)
        except OSError:
            return 0.0
    return 0.0


def get_ytdlp_version() -> str:
    """Return installed yt-dlp version string."""
    try:
        import yt_dlp.version

        return str(yt_dlp.version.__version__)
    except Exception:
        return "unknown"


def check_cryptg() -> bool:
    """Return True if cryptg C extension is importable and active."""
    try:
        import cryptg  # noqa: F401

        return True
    except ImportError:
        return False


def check_ffmpeg() -> bool:
    """Return True if both ffmpeg and ffprobe executables are available in PATH."""
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


async def check_js_runtime(name: str, custom_path: str = "") -> dict[str, Any]:
    """Check whether the configured JS challenge runtime executes and returns a version."""
    exe = custom_path.strip() or shutil.which(name) or ""
    if not exe:
        return {"name": name, "available": False, "version": None}
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            exe,
            "--version",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5.0)
        if proc.returncode != 0:
            return {"name": name, "available": False, "version": None}
        raw_out = (
            stdout.decode("utf-8", errors="ignore").strip()
            or stderr.decode("utf-8", errors="ignore").strip()
        )
        lines = raw_out.splitlines()
        if not lines:
            return {"name": name, "available": True, "version": None}
        first_line = lines[0]
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)", first_line)
        version = m.group(1) if m else first_line[:32]
        return {"name": name, "available": True, "version": version}
    except TimeoutError:
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            with contextlib.suppress(Exception):
                await proc.wait()
        return {"name": name, "available": False, "version": None}
    except Exception:
        return {"name": name, "available": False, "version": None}


def get_sse_system_payload(settings: Settings) -> dict[str, Any]:
    """Return compact system telemetry payload for SSE `system` and `hello` events."""
    return {
        "disk_free_bytes": disk_free_bytes(settings.tmp_dir),
        "disk_total_bytes": disk_total_bytes(settings.tmp_dir),
        "tmp_used_bytes": tmp_used_bytes(settings.tmp_dir),
        "rss_bytes": get_rss_bytes(),
        "load1": get_load1(),
        "ts": utcnow_iso(),
    }


async def get_system_snapshot(
    settings: Settings,
    *,
    telegram_connected: bool,
    started_monotonic: float,
) -> dict[str, Any]:
    """Return full GET /api/system payload."""
    js_info = await check_js_runtime(settings.js_runtime, settings.js_runtime_path)
    return {
        "disk_free_bytes": disk_free_bytes(settings.tmp_dir),
        "disk_total_bytes": disk_total_bytes(settings.tmp_dir),
        "tmp_used_bytes": tmp_used_bytes(settings.tmp_dir),
        "rss_bytes": get_rss_bytes(),
        "load1": get_load1(),
        "ytdlp_version": get_ytdlp_version(),
        "js_runtime": js_info,
        "ffmpeg_available": check_ffmpeg(),
        "cryptg": check_cryptg(),
        "upload_backend": settings.upload_backend,
        "telegram_connected": telegram_connected,
        "uptime_sec": max(0, int(time.monotonic() - started_monotonic)),
    }
