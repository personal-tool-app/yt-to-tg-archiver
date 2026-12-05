"""Uploader protocol, result type, and factory (Telegram implemented in Phase 3)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from app.config import Settings
from app.worker.media import MediaMeta

if TYPE_CHECKING:
    from app.events import EventBus
    from app.repo import Repo


@dataclass(frozen=True)
class UploadResult:
    """Result returned by an Uploader after sending a video."""

    chat_id: int
    message_id: int
    link: str


class Uploader(Protocol):
    """Abstract uploader interface implemented by DummyUploader and TelegramUploader."""

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    def is_connected(self) -> bool: ...

    async def upload(
        self,
        job: dict[str, Any],
        video_path: Path,
        thumb_path: Path | None,
        meta: MediaMeta,
        caption: str,
        progress_cb: Callable[[int, int], None],
        cancel_check: Callable[[], bool],
    ) -> UploadResult: ...


def get_uploader(
    settings: Settings,
    repo: Repo | None = None,
    bus: EventBus | None = None,
) -> Uploader:
    """Return configured Uploader implementation."""
    if settings.upload_backend == "dummy":
        from app.worker.dummy_uploader import DummyUploader

        return DummyUploader()
    raise NotImplementedError("TelegramUploader will be implemented in Phase 3")
