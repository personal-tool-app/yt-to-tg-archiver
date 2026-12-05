"""Unit tests for DummyUploader and uploader factory."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.worker.dummy_uploader import DummyUploader
from app.worker.media import MediaMeta
from app.worker.uploader import get_uploader


async def test_dummy_uploader_progress_and_links(tmp_path: Path) -> None:
    cfg = Settings(app_env="test", upload_backend="dummy", _env_file=None)
    uploader = get_uploader(cfg)
    assert isinstance(uploader, DummyUploader)
    await uploader.connect()
    assert uploader.is_connected() is True

    vid = tmp_path / "video.mp4"
    vid.write_bytes(b"0" * 300)
    meta = MediaMeta(duration=10.0, width=1280, height=720, codec="h264", size=300)
    seen: list[tuple[int, int]] = []
    res = await uploader.upload(
        {"id": 1, "is_streamable": True},
        vid,
        None,
        meta,
        "caption",
        lambda sent, tot: seen.append((sent, tot)),
        lambda: False,
    )
    assert res.chat_id == -1001
    assert res.message_id == 101
    assert res.link == "https://t.me/c/1/101"
    assert seen[-1] == (300, 300)
    await uploader.disconnect()
    assert uploader.is_connected() is False
