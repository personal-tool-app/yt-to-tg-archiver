"""Temporary directory cleanup and disk usage helpers."""

from __future__ import annotations

import shutil
from pathlib import Path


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
