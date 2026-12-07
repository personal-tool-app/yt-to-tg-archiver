"""Unit tests for downloader fetch_info, validate_info, guards, and cookie copies."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.errors import AppError
from app.worker.downloader import (
    FormatPlan,
    download,
    fetch_info,
    find_downloaded_file,
    parse_rate,
    prepare_cookie_copy,
    save_cookie_copy_back,
    validate_info,
)


def _test_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "upload_backend": "dummy",
        "data_dir": tmp_path / "data",
        "tmp_dir": tmp_path / "tmp",
        "max_file_size_mb": 10,
        "disk_hard_stop_mb": 1,
        "min_free_disk_mb": 2,
        "_env_file": None,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_parse_rate_and_validate_info() -> None:
    assert parse_rate("") is None
    assert parse_rate("4M") == 4 * 1024 * 1024
    assert parse_rate("500K") == 500 * 1024

    validate_info({"is_live": False, "availability": "public"})

    with pytest.raises(AppError) as exc_live:
        validate_info({"is_live": True})
    assert exc_live.value.code == "LIVE_NOT_ARCHIVABLE"

    with pytest.raises(AppError) as exc_up:
        validate_info({"live_status": "is_upcoming"})
    assert exc_up.value.code == "LIVE_NOT_ARCHIVABLE"

    with pytest.raises(AppError) as exc_priv:
        validate_info({"availability": "private"})
    assert exc_priv.value.code == "VIDEO_UNAVAILABLE"


def test_cookie_copy_in_and_atomic_back(tmp_path: Path) -> None:
    src = tmp_path / "data" / "cookies.txt"
    src.parent.mkdir(parents=True)
    valid_cookie = (
        "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1893456000\tSID\tabc\n"
    )
    src.write_text(valid_cookie, encoding="utf-8")

    work = tmp_path / "tmp" / "job_1"
    copy = prepare_cookie_copy(src, work)
    assert copy is not None and copy.exists()

    updated_cookie = valid_cookie + ".youtube.com\tTRUE\t/\tTRUE\t1893456000\tHSID\txyz\n"
    copy.write_text(updated_cookie, encoding="utf-8")
    save_cookie_copy_back(copy, src)
    assert "HSID" in src.read_text(encoding="utf-8")

    # Corrupted copy must NOT overwrite master cookies
    copy.write_text("not netscape", encoding="utf-8")
    save_cookie_copy_back(copy, src)
    assert "HSID" in src.read_text(encoding="utf-8")


async def test_fetch_info_and_download_combined_progress(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    work = tmp_path / "tmp" / "job_1"
    work.mkdir(parents=True)

    class FakeYdl:
        def __init__(self, opts: dict[str, Any]) -> None:
            self.opts = opts

        def __enter__(self) -> FakeYdl:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
            assert download is False
            return {"id": "dQw4w9WgXcQ", "title": "Test", "formats": []}

        def download(self, urls: list[str]) -> None:
            hook = self.opts["progress_hooks"][0]
            pp = self.opts["postprocessor_hooks"][0]
            hook(
                {
                    "status": "downloading",
                    "downloaded_bytes": 500,
                    "total_bytes": 1000,
                    "info_dict": {"format_id": "136"},
                }
            )
            hook(
                {
                    "status": "finished",
                    "downloaded_bytes": 1000,
                    "total_bytes": 1000,
                    "info_dict": {"format_id": "136"},
                }
            )
            hook(
                {
                    "status": "downloading",
                    "downloaded_bytes": 100,
                    "total_bytes": 200,
                    "info_dict": {"format_id": "140"},
                }
            )
            pp({"status": "started"})
            (work / "dQw4w9WgXcQ.mp4").write_bytes(b"video")
            (work / "dQw4w9WgXcQ.mp4.part").write_bytes(b"partial")

    info = await fetch_info("https://www.youtube.com/watch?v=dQw4w9WgXcQ", cfg, ydl_factory=FakeYdl)
    assert info["id"] == "dQw4w9WgXcQ"

    progress_events: list[tuple[int, int | None]] = []
    phases: list[str] = []
    plan = FormatPlan("136+140", 720, 1200, "mp4", True)
    out = await download(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "dQw4w9WgXcQ",
        plan,
        work,
        cfg,
        on_progress=lambda d, t: progress_events.append((d, t)),
        on_phase=lambda p: phases.append(p),
        disk_free_fn=lambda _: 100 * 1024 * 1024,
        ydl_factory=FakeYdl,
    )
    assert out == work / "dQw4w9WgXcQ.mp4"
    assert progress_events[-1] == (1100, 1200)
    assert phases == ["merging"]


async def test_download_guards_cancel_size_and_disk(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, max_file_size_mb=1)
    work = tmp_path / "tmp" / "job_2"
    plan = FormatPlan("18", 360, 500, "mp4", True)

    class OversizeYdl:
        def __init__(self, opts: dict[str, Any]) -> None:
            self.opts = opts

        def __enter__(self) -> OversizeYdl:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def download(self, urls: list[str]) -> None:
            self.opts["progress_hooks"][0](
                {
                    "status": "downloading",
                    "downloaded_bytes": 2 * 1024 * 1024,
                    "info_dict": {"format_id": "18"},
                }
            )

    with pytest.raises(AppError) as exc_big:
        await download(
            "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "aaaaaaaaaaa",
            plan,
            work,
            cfg,
            disk_free_fn=lambda _: 100 * 1024 * 1024,
            ydl_factory=OversizeYdl,
        )
    assert exc_big.value.code == "FILE_TOO_LARGE"

    with pytest.raises(AppError) as exc_disk:
        await download(
            "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "aaaaaaaaaaa",
            plan,
            work,
            cfg,
            disk_free_fn=lambda _: 100,  # below 1MB hard stop
            ydl_factory=OversizeYdl,
        )
    assert exc_disk.value.code == "INSUFFICIENT_DISK"

    ev = threading.Event()
    ev.set()
    with pytest.raises(asyncio.CancelledError):
        await download(
            "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "aaaaaaaaaaa",
            plan,
            work,
            cfg,
            cancel_event=ev,
            disk_free_fn=lambda _: 100 * 1024 * 1024,
            ydl_factory=OversizeYdl,
        )


def test_find_downloaded_file_mkv_fallback(tmp_path: Path) -> None:
    (tmp_path / "abc12345678.part").write_bytes(b"1")
    (tmp_path / "abc12345678.jpg").write_bytes(b"2")
    (tmp_path / "abc12345678.mkv").write_bytes(b"12345")
    found = find_downloaded_file(tmp_path, "abc12345678")
    assert found.name == "abc12345678.mkv"


def test_build_download_opts_mkv_omits_movflags(tmp_path: Path) -> None:
    from app.worker.downloader import build_download_opts

    cfg = _test_settings(tmp_path)
    mp4_opts = build_download_opts(
        tmp_path,
        FormatPlan("136+140", 720, 1000, "mp4", True),
        cfg,
        None,
        progress_hooks=[],
        postprocessor_hooks=[],
    )
    mkv_opts = build_download_opts(
        tmp_path,
        FormatPlan("244+251", 480, 1000, "mkv", False),
        cfg,
        None,
        progress_hooks=[],
        postprocessor_hooks=[],
    )
    assert "-movflags" in mp4_opts["postprocessor_args"]["merger+ffmpeg_o"]
    assert "-movflags" not in mkv_opts["postprocessor_args"]["merger+ffmpeg_o"]
    assert mkv_opts["postprocessor_args"]["merger+ffmpeg_o"] == ["-c", "copy"]


def test_save_cookie_copy_back_respects_concurrent_update_and_delete(tmp_path: Path) -> None:
    import os

    from app.worker.downloader import prepare_cookie_copy, save_cookie_copy_back

    master = tmp_path / "data" / "cookies.txt"
    master.parent.mkdir(parents=True, exist_ok=True)
    old_cookie = (
        "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\told_val\n"
    )
    new_cookie = (
        "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tnew_user_val\n"
    )
    master.write_text(old_cookie, encoding="utf-8")
    orig_mtime_ns = master.stat().st_mtime_ns
    copy_path = prepare_cookie_copy(master, tmp_path / "work")
    assert copy_path is not None

    # Simulate user uploading fresh cookies while job is running
    master.write_text(new_cookie, encoding="utf-8")
    os.utime(master, ns=(orig_mtime_ns + 1_000_000, orig_mtime_ns + 1_000_000))
    save_cookie_copy_back(copy_path, master, expected_mtime_ns=orig_mtime_ns)
    assert "new_user_val" in master.read_text(encoding="utf-8")

    # Simulate user deleting cookies while job is running
    master.unlink()
    save_cookie_copy_back(copy_path, master, expected_mtime_ns=orig_mtime_ns)
    assert not master.exists()
