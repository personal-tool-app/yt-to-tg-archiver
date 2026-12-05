"""Unit tests for ffprobe JSON parsing and thumbnail seek calculation."""

from __future__ import annotations

import json

import pytest

from app.errors import AppError
from app.worker.media import compute_thumbnail_seek, parse_ffprobe_json


def test_parse_ffprobe_json_valid() -> None:
    sample = json.dumps(
        {
            "streams": [{"codec_name": "h264", "width": 1280, "height": 720}],
            "format": {"duration": "1832.45", "size": "412345678"},
        }
    )
    meta = parse_ffprobe_json(sample)
    assert meta.codec == "h264"
    assert meta.width == 1280
    assert meta.height == 720
    assert meta.duration == pytest.approx(1832.45)
    assert meta.size == 412345678


def test_parse_ffprobe_json_invalid_raises_probe_failed() -> None:
    with pytest.raises(AppError) as exc_bad:
        parse_ffprobe_json("not json")
    assert exc_bad.value.code == "PROBE_FAILED"

    with pytest.raises(AppError) as exc_empty:
        parse_ffprobe_json('{"streams": []}')
    assert exc_empty.value.code == "PROBE_FAILED"


def test_compute_thumbnail_seek() -> None:
    assert compute_thumbnail_seek(1.5) == 0.0
    assert compute_thumbnail_seek(5.0) == 1.0
    assert compute_thumbnail_seek(100.0) == 10.0
    assert compute_thumbnail_seek(3600.0) == 60.0
