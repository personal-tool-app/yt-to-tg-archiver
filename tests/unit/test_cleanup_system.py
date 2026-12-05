"""Unit tests for tmp cleanup helpers and system diagnostics."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.system import (
    check_cryptg,
    check_js_runtime,
    get_load1,
    get_rss_bytes,
    get_sse_system_payload,
    get_ytdlp_version,
)
from app.worker.cleanup import (
    disk_free_bytes,
    disk_total_bytes,
    has_enough_disk,
    job_dir,
    remove_job_dir,
    sweep_orphans,
    tmp_used_bytes,
    wipe_tmp,
)


def test_cleanup_wipe_sweep_and_disk(tmp_path: Path) -> None:
    tmp_dir = tmp_path / "tmp"
    tmp_dir.mkdir()
    keep = tmp_dir / ".gitkeep"
    keep.write_text("", encoding="utf-8")

    j1 = job_dir(tmp_dir, 1)
    j1.mkdir()
    (j1 / "a.mp4").write_bytes(b"123456")
    j2 = job_dir(tmp_dir, 2)
    j2.mkdir()
    (j2 / "b.mp4").write_bytes(b"1234")

    assert tmp_used_bytes(tmp_dir) == 10

    removed = sweep_orphans(tmp_dir, active_job_id=2)
    assert removed == ["job_1"]
    assert not j1.exists()
    assert j2.exists()
    assert keep.exists()

    remove_job_dir(tmp_dir, 2)
    assert not j2.exists()

    (tmp_dir / "stray.tmp").write_bytes(b"xx")
    wipe_tmp(tmp_dir)
    assert keep.exists()
    assert tmp_used_bytes(tmp_dir) == 0
    assert disk_free_bytes(tmp_dir) > 0
    assert disk_total_bytes(tmp_dir) >= disk_free_bytes(tmp_dir)
    assert has_enough_disk(tmp_dir, 1024) is True


async def test_system_metrics_and_runtime_checks(tmp_path: Path) -> None:
    assert get_rss_bytes() >= 0
    assert get_load1() >= 0.0
    assert get_ytdlp_version() != "unknown"
    assert isinstance(check_cryptg(), bool)

    missing_js = await check_js_runtime("nonexistent_runtime_xyz")
    assert missing_js == {"name": "nonexistent_runtime_xyz", "available": False, "version": None}

    cfg = Settings(app_env="test", upload_backend="dummy", tmp_dir=tmp_path, _env_file=None)
    payload = get_sse_system_payload(cfg)
    assert set(payload.keys()) == {
        "disk_free_bytes",
        "disk_total_bytes",
        "tmp_used_bytes",
        "rss_bytes",
        "load1",
        "ts",
    }
