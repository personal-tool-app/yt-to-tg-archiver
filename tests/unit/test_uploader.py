"""Unit tests for TelegramUploader, FloodWait, retries, auth mapping, and links."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from telethon import errors
from telethon.tl.types import DocumentAttributeVideo

from app.config import Settings
from app.db import connect, init_db
from app.errors import AppError
from app.events import EventBus
from app.repo import Repo
from app.worker.media import MediaMeta
from app.worker.uploader import TelegramUploader, build_message_link


def _tg_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "upload_backend": "telegram",
        "data_dir": tmp_path / "data",
        "tmp_dir": tmp_path / "tmp",
        "tg_api_id": 12345,
        "tg_api_hash": "hash123",
        "tg_bot_token": "123:TOKEN",
        "tg_channel_id": -1001234567890,
        "tg_max_flood_retries": 2,
        "_env_file": None,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_build_message_link_private_and_public() -> None:
    assert build_message_link(-1001234567890, 42) == "https://t.me/c/1234567890/42"
    assert build_message_link(-1001234567890, 42, "my_channel") == "https://t.me/my_channel/42"
    assert build_message_link(-1001234567890, 42, "@my_channel") == "https://t.me/my_channel/42"


async def test_telegram_uploader_send_file_args_and_path_str(tmp_path: Path) -> None:
    cfg = _tg_settings(tmp_path)
    captured: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, **kw: Any) -> None:
            captured["init_kwargs"] = kw
            self.connected = False

        async def start(self, bot_token: str) -> None:
            self.connected = True

        async def get_entity(self, peer: Any) -> Any:
            return SimpleNamespace(id=1234567890, title="Archive")

        def is_connected(self) -> bool:
            return self.connected

        async def disconnect(self) -> None:
            self.connected = False

        async def send_file(self, target: Any, **kw: Any) -> Any:
            captured["send_kwargs"] = kw
            cb = kw["progress_callback"]
            cb(512, 1024)
            cb(1024, 1024)
            return SimpleNamespace(id=777)

    uploader = TelegramUploader(cfg, client_factory=FakeClient)
    await uploader.connect()
    assert captured["init_kwargs"]["flood_sleep_threshold"] == 0
    assert captured["init_kwargs"]["receive_updates"] is False

    video = tmp_path / "video.mp4"
    video.write_bytes(b"video-content")
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"jpg-content")
    meta = MediaMeta(duration=125.7, width=1280, height=720, codec="h264", size=13)
    seen_prog: list[tuple[int, int]] = []

    res = await uploader.upload(
        {"id": 1, "is_streamable": True},
        video,
        thumb,
        meta,
        "caption text",
        lambda s, t: seen_prog.append((s, t)),
        lambda: False,
    )
    assert res.message_id == 777
    assert res.link == "https://t.me/c/1234567890/777"

    skw = captured["send_kwargs"]
    assert isinstance(skw["file"], str) and skw["file"] == str(video)
    assert isinstance(skw["thumb"], str) and skw["thumb"] == str(thumb)
    assert skw["supports_streaming"] is True
    assert skw["force_document"] is False
    assert skw["part_size_kb"] == 512
    assert len(skw["attributes"]) == 1
    attr = skw["attributes"][0]
    assert isinstance(attr, DocumentAttributeVideo)
    assert (attr.duration, attr.w, attr.h, attr.supports_streaming) == (125, 1280, 720, True)
    assert seen_prog == [(512, 1024), (1024, 1024)]
    await uploader.disconnect()


async def test_telegram_uploader_flood_wait_and_exhaustion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _tg_settings(tmp_path, tg_max_flood_retries=2)
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()
    q = bus.subscribe()

    slept: list[float] = []

    async def fake_sleep(sec: float) -> None:
        slept.append(sec)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    calls = 0

    class FloodClient:
        def __init__(self, **kw: Any) -> None:
            self.connected = True

        async def start(self, bot_token: str) -> None:
            return None

        async def get_entity(self, peer: Any) -> Any:
            return SimpleNamespace(id=1)

        def is_connected(self) -> bool:
            return True

        async def disconnect(self) -> None:
            return None

        async def send_file(self, target: Any, **kw: Any) -> Any:
            nonlocal calls
            calls += 1
            if calls <= 2:
                err = errors.FloodWaitError(request=None, capture=10)
                err.seconds = 10
                raise err
            return SimpleNamespace(id=55)

    try:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "dQw4w9WgXcQ",
                    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                }
            ]
        )
        job = await repo.claim_next_job()
        assert job is not None

        uploader = TelegramUploader(cfg, repo=repo, bus=bus, client_factory=FloodClient)
        await uploader.connect()
        res = await uploader.upload(
            job,
            tmp_path / "v.mp4",
            None,
            MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=100),
            "cap",
            lambda s, t: None,
            lambda: False,
        )
        assert res.message_id == 55
        # Two FloodWaits of 10s -> slept (10+2) * 2 = 24 one-second ticks
        assert len(slept) == 24

        events = []
        while not q.empty():
            ev = q.get_nowait()
            if ev is not None:
                events.append(ev)
        flood_updates = [
            e.data
            for e in events
            if e.event == "job_update" and e.data["phase_detail"] == "flood_wait"
        ]
        assert len(flood_updates) >= 2
        assert flood_updates[0]["wait_until"] is not None

        # Exceeding max_flood_retries -> UPLOAD_FAILED
        calls = -10  # will fail > 2 times
        with pytest.raises(AppError) as exc_fw:
            await uploader.upload(
                job,
                tmp_path / "v.mp4",
                None,
                MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=100),
                "cap",
                lambda s, t: None,
                lambda: False,
            )
        assert exc_fw.value.code == "UPLOAD_FAILED"
        assert exc_fw.value.retryable is True
    finally:
        await conn.close()


async def test_telegram_uploader_network_retry_and_auth_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _tg_settings(tmp_path)
    slept: list[float] = []

    async def fake_sleep(sec: float) -> None:
        slept.append(sec)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    attempts = 0

    class NetClient:
        def __init__(self, **kw: Any) -> None:
            return None

        async def start(self, bot_token: str) -> None:
            return None

        async def get_entity(self, peer: Any) -> Any:
            return SimpleNamespace(id=1)

        def is_connected(self) -> bool:
            return True

        async def disconnect(self) -> None:
            return None

        async def send_file(self, target: Any, **kw: Any) -> Any:
            nonlocal attempts
            attempts += 1
            if attempts <= 3:
                raise ConnectionError("socket reset")
            return SimpleNamespace(id=88)

    uploader = TelegramUploader(cfg, client_factory=NetClient)
    await uploader.connect()
    res = await uploader.upload(
        {"id": 1, "is_streamable": False},
        tmp_path / "v.mkv",
        None,
        MediaMeta(duration=10.0, width=640, height=360, codec="vp9", size=100),
        "cap",
        lambda s, t: None,
        lambda: False,
    )
    assert res.message_id == 88
    assert len(slept) == 5 + 15 + 45

    class AuthFailClient(NetClient):
        async def send_file(self, target: Any, **kw: Any) -> Any:
            raise errors.ChatWriteForbiddenError(request=None)

    uploader2 = TelegramUploader(cfg, client_factory=AuthFailClient)
    await uploader2.connect()
    with pytest.raises(AppError) as exc_auth:
        await uploader2.upload(
            {"id": 1, "is_streamable": True},
            tmp_path / "v.mp4",
            None,
            MediaMeta(duration=10.0, width=640, height=360, codec="h264", size=100),
            "cap",
            lambda s, t: None,
            lambda: False,
        )
    assert exc_auth.value.code == "TELEGRAM_AUTH"
    assert exc_auth.value.auto_pause == "TELEGRAM_AUTH"
