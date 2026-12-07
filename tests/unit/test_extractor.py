"""Unit tests for flat-playlist channel/playlist extractor."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.config import Settings
from app.db import connect, init_db
from app.events import EventBus
from app.repo import Repo
from app.worker.extractor import resolve_source


async def test_resolve_channel_tabs_batches_200_and_skips_missing_tab(tmp_path: Path) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()
    q = bus.subscribe()

    # 250 unique videos on /videos + 1 duplicate + 1 invalid id + 1 non-youtube entry
    video_entries = [
        {"id": f"vid_{i:07d}", "title": f"Video {i}", "duration": 60, "ie_key": "Youtube"}
        for i in range(250)
    ]
    video_entries.append({"id": "vid_0000001", "title": "Dup", "ie_key": "Youtube"})
    video_entries.append({"id": "short", "title": "Bad ID", "ie_key": "Youtube"})
    video_entries.append({"id": "ext12345678", "title": "Other site", "ie_key": "Vimeo"})

    class FakeYdl:
        def __init__(self, opts: dict[str, Any]) -> None:
            self.opts = opts

        def __enter__(self) -> FakeYdl:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, target_url: str, download: bool = False) -> dict[str, Any] | None:
            assert download is False
            assert self.opts["extract_flat"] == "in_playlist"
            if target_url.endswith("/videos"):
                return {"title": "My Channel", "entries": video_entries}
            if target_url.endswith("/shorts"):
                raise RuntimeError("This channel does not have a shorts tab")
            return {
                "title": "My Channel",
                "entries": [{"id": "stream_0001", "title": "Live archive", "ie_key": "Youtube"}],
            }

    woke = 0

    def wake() -> None:
        nonlocal woke
        woke += 1

    try:
        src = await repo.create_source(kind="channel", input_url="https://www.youtube.com/@chan")
        await resolve_source(
            src["id"],
            "https://www.youtube.com/@chan",
            "channel",
            ["videos", "shorts", "streams"],
            cfg,
            repo,
            bus,
            wake_fn=wake,
            ydl_factory=FakeYdl,
        )

        final_src = await repo.get_source(src["id"])
        assert final_src is not None
        assert final_src["status"] == "ready"
        assert final_src["title"] == "My Channel"
        assert final_src["total_found"] == 251
        assert final_src["added"] == 251
        assert woke >= 2

        events = []
        while not q.empty():
            ev = q.get_nowait()
            if ev is not None and ev.event == "source_update":
                events.append(ev.data)
        assert len(events) >= 3  # 2 batches + streams batch + ready
        assert events[-1]["status"] == "ready"
        assert events[-1]["added"] == 251
    finally:
        await conn.close()


async def test_resolve_source_propagates_priority(tmp_path: Path) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    conn = await connect(cfg.db_file)
    await init_db(conn)
    repo = Repo(conn)
    bus = EventBus()

    class SingleYdl:
        def __init__(self, opts: dict[str, Any]) -> None:
            self.opts = opts

        def __enter__(self) -> SingleYdl:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
            return {
                "title": "Priority List",
                "entries": [{"id": "dQw4w9WgXcQ", "title": "V1", "ie_key": "Youtube"}],
            }

    try:
        src = await repo.create_source(
            kind="playlist",
            input_url="https://www.youtube.com/playlist?list=PL1234567890",
            status="resolving",
        )
        await resolve_source(
            src["id"],
            "https://www.youtube.com/playlist?list=PL1234567890",
            "playlist",
            ["videos"],
            cfg,
            repo,
            bus,
            priority=7,
            ydl_factory=SingleYdl,
        )
        items, total = await repo.list_jobs()
        assert total == 1
        assert items[0]["priority"] == 7
    finally:
        await conn.close()
