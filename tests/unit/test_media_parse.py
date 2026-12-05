"""Unit tests for ffprobe JSON parsing and thumbnail seek calculation."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.errors import AppError
from app.worker.media import compute_thumbnail_seek, make_thumbnail, parse_ffprobe_json, probe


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


async def test_probe_subprocess_success_and_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"fake-video-bytes")

    class _FakeProc:
        def __init__(self, returncode: int, stdout: bytes, stderr: bytes) -> None:
            self.returncode = returncode
            self._stdout = stdout
            self._stderr = stderr

        async def communicate(self) -> tuple[bytes, bytes]:
            return self._stdout, self._stderr

    payload = json.dumps(
        {
            "streams": [{"codec_name": "h264", "width": 640, "height": 360}],
            "format": {"duration": "42.0"},
        }
    ).encode("utf-8")

    captured_kwargs: dict[str, Any] = {}

    async def fake_exec(*args: Any, **kwargs: Any) -> _FakeProc:
        captured_kwargs.update(kwargs)
        assert args[0] == "ffprobe"
        return _FakeProc(0, payload, b"")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    meta = await probe(video)
    assert meta.width == 640
    assert meta.height == 360
    assert meta.size == len(b"fake-video-bytes")
    assert captured_kwargs["stdin"] == asyncio.subprocess.DEVNULL

    async def fake_exec_fail(*_args: Any, **_kwargs: Any) -> _FakeProc:
        return _FakeProc(1, b"", b"Invalid data")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_fail)
    with pytest.raises(AppError) as exc_info:
        await probe(video)
    assert exc_info.value.code == "PROBE_FAILED"


async def test_make_thumbnail_success_and_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"video")

    class _FakeProc:
        def __init__(self, returncode: int, out_file: Path | None = None) -> None:
            self.returncode = returncode
            self._out_file = out_file

        async def communicate(self) -> tuple[bytes, bytes]:
            if self.returncode == 0 and self._out_file is not None:
                self._out_file.write_bytes(b"\xff\xd8\xff" + b"0" * 128)
            return b"", b"err"

    async def fake_exec_ok(*args: Any, **_kwargs: Any) -> _FakeProc:
        assert args[0] == "ffmpeg"
        assert "-nostdin" in args
        return _FakeProc(0, Path(args[-1]))

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_ok)
    thumb = await make_thumbnail(video, 100.0, tmp_path)
    assert thumb is not None
    assert thumb.exists()

    async def fake_exec_err(*_args: Any, **_kwargs: Any) -> _FakeProc:
        return _FakeProc(1)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_err)
    assert await make_thumbnail(video, 100.0, tmp_path) is None
