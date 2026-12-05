"""Unit tests for pure resolution-ladder format selection (choose_format)."""

from __future__ import annotations

import pytest

from app.errors import AppError
from app.worker.downloader import choose_format

MIB = 1024 * 1024
LADDER = [720, 480, 360, 240]
MAX_BYTES = 1900 * MIB
SAFETY_BYTES = 300 * MIB


def test_selects_720p_avc1_plus_m4a_with_language_preference() -> None:
    info = {
        "duration": 600,
        "formats": [
            {
                "format_id": "134",
                "vcodec": "avc1.4d401f",
                "acodec": "none",
                "height": 360,
                "tbr": 500,
                "filesize": 40 * MIB,
            },
            {
                "format_id": "136",
                "vcodec": "avc1.4d401f",
                "acodec": "none",
                "height": 720,
                "tbr": 1500,
                "filesize": 120 * MIB,
            },
            {
                "format_id": "299",
                "vcodec": "avc1.64002a",
                "acodec": "none",
                "height": 1080,
                "tbr": 3500,
                "filesize": 280 * MIB,
            },
            {
                "format_id": "140-en",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "language_preference": 10,
                "filesize": 10 * MIB,
            },
            {
                "format_id": "140-es",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "language_preference": 0,
                "filesize": 10 * MIB,
            },
        ],
    }
    plan = choose_format(
        info,
        ladder=LADDER,
        max_bytes=MAX_BYTES,
        free_bytes=10_000 * MIB,
        safety_bytes=SAFETY_BYTES,
    )
    assert plan.format_id == "136+140-en"
    assert plan.height == 720
    assert plan.est_bytes == 130 * MIB
    assert plan.merge_ext == "mp4"
    assert plan.is_streamable is True


def test_long_2h_video_downgrades_720_to_480() -> None:
    # 720p estimated at 2200 MiB (> 1900 MiB), 480p estimated at 900 MiB (<= 1900 MiB)
    info = {
        "duration": 7200,
        "formats": [
            {
                "format_id": "136",
                "vcodec": "avc1.4d401f",
                "acodec": "none",
                "height": 720,
                "filesize": 2100 * MIB,
            },
            {
                "format_id": "135",
                "vcodec": "avc1.4d401f",
                "acodec": "none",
                "height": 480,
                "filesize": 800 * MIB,
            },
            {
                "format_id": "140",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "filesize": 100 * MIB,
            },
        ],
    }
    plan = choose_format(
        info,
        ladder=LADDER,
        max_bytes=MAX_BYTES,
        free_bytes=5000 * MIB,
        safety_bytes=SAFETY_BYTES,
    )
    assert plan.format_id == "135+140"
    assert plan.height == 480
    assert plan.est_bytes is not None and plan.est_bytes <= MAX_BYTES
    assert plan.is_streamable is True


def test_fallback_non_h264_only_uses_mkv_not_streamable() -> None:
    info = {
        "duration": 300,
        "formats": [
            {
                "format_id": "248",
                "vcodec": "vp9",
                "acodec": "none",
                "height": 1080,
                "filesize": 200 * MIB,
            },
            {
                "format_id": "244",
                "vcodec": "vp9",
                "acodec": "none",
                "height": 480,
                "filesize": 60 * MIB,
            },
            {
                "format_id": "251",
                "vcodec": "none",
                "acodec": "opus",
                "ext": "webm",
                "abr": 128,
                "filesize": 8 * MIB,
            },
        ],
    }
    plan = choose_format(
        info,
        ladder=LADDER,
        max_bytes=MAX_BYTES,
        free_bytes=5000 * MIB,
        safety_bytes=SAFETY_BYTES,
    )
    assert plan.format_id == "244+251"
    assert plan.height == 480
    assert plan.merge_ext == "mkv"
    assert plan.is_streamable is False


def test_insufficient_disk_rejected_without_downloading() -> None:
    info = {
        "duration": 600,
        "formats": [
            {
                "format_id": "136",
                "vcodec": "avc1.4d401f",
                "acodec": "none",
                "height": 720,
                "filesize": 400 * MIB,
            },
            {
                "format_id": "140",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "filesize": 20 * MIB,
            },
        ],
    }
    # need = 420 * 2.1 + 300 = 1182 MiB; free = 1000 MiB -> INSUFFICIENT_DISK
    with pytest.raises(AppError) as exc_info:
        choose_format(
            info,
            ladder=LADDER,
            max_bytes=MAX_BYTES,
            free_bytes=1000 * MIB,
            safety_bytes=SAFETY_BYTES,
        )
    assert exc_info.value.code == "INSUFFICIENT_DISK"


def test_unknown_size_uses_conservative_disk_bound() -> None:
    info = {
        "duration": 0,
        "formats": [
            {"format_id": "18", "vcodec": "avc1.42001E", "acodec": "mp4a.40.2", "height": 360}
        ],
    }
    # Conservative threshold: 2 * MAX_BYTES + SAFETY_BYTES = 4100 MiB
    with pytest.raises(AppError) as exc_low:
        choose_format(
            info,
            ladder=LADDER,
            max_bytes=MAX_BYTES,
            free_bytes=4000 * MIB,
            safety_bytes=SAFETY_BYTES,
        )
    assert exc_low.value.code == "INSUFFICIENT_DISK"

    ok = choose_format(
        info,
        ladder=LADDER,
        max_bytes=MAX_BYTES,
        free_bytes=4200 * MIB,
        safety_bytes=SAFETY_BYTES,
    )
    assert ok.format_id == "18"
    assert ok.est_bytes is None
    assert ok.is_streamable is True


def test_progressive_only_and_file_too_large_and_empty() -> None:
    prog_info = {
        "duration": 100,
        "formats": [
            {
                "format_id": "18",
                "vcodec": "avc1.42001E",
                "acodec": "mp4a.40.2",
                "height": 360,
                "tbr": 400,
            },
        ],
    }
    plan = choose_format(
        prog_info,
        ladder=LADDER,
        max_bytes=MAX_BYTES,
        free_bytes=5000 * MIB,
        safety_bytes=SAFETY_BYTES,
    )
    assert plan.format_id == "18"
    assert plan.height == 360

    huge_info = {
        "duration": 10000,
        "formats": [
            {
                "format_id": "18",
                "vcodec": "avc1.42001E",
                "acodec": "mp4a.40.2",
                "height": 360,
                "filesize": 2000 * MIB,
            },
        ],
    }
    with pytest.raises(AppError) as exc_big:
        choose_format(
            huge_info,
            ladder=LADDER,
            max_bytes=MAX_BYTES,
            free_bytes=20_000 * MIB,
            safety_bytes=SAFETY_BYTES,
        )
    assert exc_big.value.code == "FILE_TOO_LARGE"

    with pytest.raises(AppError) as exc_empty:
        choose_format(
            {"duration": 100, "formats": []},
            ladder=LADDER,
            max_bytes=MAX_BYTES,
            free_bytes=5000 * MIB,
            safety_bytes=SAFETY_BYTES,
        )
    assert exc_empty.value.code == "NO_COMPATIBLE_FORMAT"
