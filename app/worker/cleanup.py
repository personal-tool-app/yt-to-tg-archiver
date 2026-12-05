"""Temporary directory cleanup and disk usage helpers."""

from __future__ import annotations

import shutil
from pathlib import Path


def job_dir(tmp_dir: Path, job_id: int) -> Path:
    """Return the per-job temporary working directory path."""
    return tmp_dir / f"job_{job_id}"


def wipe_tmp(tmp_dir: Path) -> int:
    """Remove all files and subdirectories under tmp_dir (preserving .gitkeep)."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    removed = 0
    for entry in list(tmp_dir.iterdir()):
        if entry.name == ".gitkeep":
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
        removed += 1
    return removed


def remove_job_dir(tmp_dir: Path, job_id: int) -> None:
    """Safely remove a specific job temporary directory (ignore errors)."""
    target = job_dir(tmp_dir, job_id)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)


def sweep_orphans(tmp_dir: Path, active_job_id: int | None = None) -> list[str]:
    """Delete orphan job_* directories in tmp_dir that do not belong to active_job_id."""
    if not tmp_dir.exists():
        return []
    expected = f"job_{active_job_id}" if active_job_id is not None else None
    removed: list[str] = []
    for entry in list(tmp_dir.iterdir()):
        if entry.name == ".gitkeep":
            continue
        if not entry.name.startswith("job_"):
            continue
        if expected is not None and entry.name == expected:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
        removed.append(entry.name)
    return removed


def disk_free_bytes(path: Path) -> int:
    """Return free bytes available on the filesystem containing path."""
    target = path if path.exists() else path.parent
    target.mkdir(parents=True, exist_ok=True)
    return int(shutil.disk_usage(target).free)


def disk_total_bytes(path: Path) -> int:
    """Return total bytes on the filesystem containing path."""
    target = path if path.exists() else path.parent
    target.mkdir(parents=True, exist_ok=True)
    return int(shutil.disk_usage(target).total)


def tmp_used_bytes(tmp_dir: Path) -> int:
    """Sum total size in bytes of files currently in tmp_dir."""
    if not tmp_dir.exists():
        return 0
    total = 0
    for item in tmp_dir.rglob("*"):
        if item.is_file() and item.name != ".gitkeep":
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def has_enough_disk(path: Path, need_bytes: int) -> bool:
    """Return True if free disk space is at least need_bytes."""
    return disk_free_bytes(path) >= need_bytes
