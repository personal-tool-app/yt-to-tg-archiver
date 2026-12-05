"""Dummy uploader for dev/testing without Telegram network calls."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.worker.media import MediaMeta
from app.worker.uploader import UploadResult


class DummyUploader:
    """In-memory simulated uploader that never reads video file contents into RAM."""

    def __init__(self, *, step_delay: float = 0.0, steps: int = 3) -> None:
        self.step_delay = step_delay
        self.steps = max(1, steps)
        self._connected = False
        self._next_message_id = 100
        self.chat_id = -1001

    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    async def upload(
        self,
        job: dict[str, Any],
        video_path: Path,
        thumb_path: Path | None,
        meta: MediaMeta,
        caption: str,
        progress_cb: Callable[[int, int], None],
        cancel_check: Callable[[], bool],
    ) -> UploadResult:
        del job, thumb_path, caption
        file_size = await asyncio.to_thread(
            lambda: video_path.stat().st_size if video_path.exists() else max(1, meta.size)
        )
        total = max(1, file_size)
        for i in range(1, self.steps + 1):
            if cancel_check():
                raise asyncio.CancelledError()
            if self.step_delay > 0:
                await asyncio.sleep(self.step_delay)
                if cancel_check():
                    raise asyncio.CancelledError()
            sent = (total * i) // self.steps
            progress_cb(sent, total)

        self._next_message_id += 1
        msg_id = self._next_message_id
        return UploadResult(
            chat_id=self.chat_id,
            message_id=msg_id,
            link=f"https://t.me/c/1/{msg_id}",
        )
