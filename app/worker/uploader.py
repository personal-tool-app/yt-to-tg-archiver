"""Uploader protocol, Telegram MTProto uploader (Telethon), and factory."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from telethon import TelegramClient, errors
from telethon.tl.types import DocumentAttributeVideo, PeerChannel

from app.config import Settings
from app.errors import AppError
from app.system import check_cryptg
from app.worker.media import MediaMeta

if TYPE_CHECKING:
    from app.events import EventBus
    from app.repo import Repo

logger = logging.getLogger(__name__)

_AUTH_ERRORS: tuple[type[BaseException], ...] = (
    errors.AuthKeyError,
    errors.AccessTokenInvalidError,
    errors.AccessTokenExpiredError,
    errors.ChatWriteForbiddenError,
    errors.ChannelPrivateError,
    errors.ChatAdminRequiredError,
    errors.UserBannedInChannelError,
)
_SIZE_ERRORS: tuple[type[BaseException], ...] = tuple(
    cls
    for cls in (
        getattr(errors, "FilePartsInvalidError", None),
        getattr(errors, "FilePartTooBigError", None),
        getattr(errors, "FileTooBigError", None),
    )
    if cls is not None
)
_NET_RETRY_DELAYS = (5, 15, 45)
_CRYPTO_WARNED = False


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


def build_message_link(chat_id: int, message_id: int, username: str = "") -> str:
    """Build Telegram message link for public (@username) or private (-100...) channels."""
    clean_user = (username or "").strip().lstrip("@")
    if clean_user:
        return f"https://t.me/{clean_user}/{message_id}"
    raw = str(chat_id)
    abs_id = raw[4:] if raw.startswith("-100") else str(abs(chat_id))
    return f"https://t.me/c/{abs_id}/{message_id}"


def _iso_after(seconds: float) -> str:
    dt = datetime.now(UTC) + timedelta(seconds=seconds)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


async def _sleep_cancelable(seconds: int, cancel_check: Callable[[], bool]) -> None:
    for _ in range(max(0, seconds)):
        if cancel_check():
            raise asyncio.CancelledError()
        await asyncio.sleep(1)
    if cancel_check():
        raise asyncio.CancelledError()


class TelegramUploader:
    """Telethon Bot-Token MTProto uploader streaming directly from disk path."""

    def __init__(
        self,
        settings: Settings,
        repo: Repo | None = None,
        bus: EventBus | None = None,
        *,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.bus = bus
        self._client_factory = client_factory
        self._client: Any = None
        self._target: Any = None

    async def connect(self) -> None:
        """Connect Telethon using Bot Token and resolve target channel entity."""
        global _CRYPTO_WARNED
        if not check_cryptg() and not _CRYPTO_WARNED:
            _CRYPTO_WARNED = True
            logger.warning("cryptg is not available; Telegram upload encryption will be slower")

        abs_id = self.settings.tg_channel_abs_id
        if (
            not self.settings.tg_api_id
            or not self.settings.tg_api_hash
            or not self.settings.tg_bot_token
            or abs_id is None
        ):
            raise AppError.from_catalog(
                "TELEGRAM_AUTH",
                "Thiếu thông tin cấu hình Telegram (API ID/Hash, Bot Token hoặc Channel ID).",
            )

        session_str = str(self.settings.tg_session_path)
        kwargs = {
            "session": session_str,
            "api_id": self.settings.tg_api_id,
            "api_hash": self.settings.tg_api_hash,
            "flood_sleep_threshold": 0,
            "request_retries": 3,
            "connection_retries": 5,
            "retry_delay": 2,
            "auto_reconnect": True,
            "timeout": 20,
            "receive_updates": False,
            "device_model": "yt-to-tg-archiver",
        }
        client = (
            self._client_factory(**kwargs)
            if self._client_factory is not None
            else TelegramClient(**kwargs)
        )
        try:
            await client.start(bot_token=self.settings.tg_bot_token)
            target = await client.get_entity(PeerChannel(abs_id))
        except _AUTH_ERRORS as exc:
            with contextlib.suppress(Exception):
                await client.disconnect()
            raise AppError.from_catalog("TELEGRAM_AUTH", f"Telegram auth error: {exc}") from exc
        except ValueError as exc:
            with contextlib.suppress(Exception):
                await client.disconnect()
            raise AppError.from_catalog(
                "TELEGRAM_AUTH",
                f"Không tìm thấy channel Telegram (-100{abs_id}): {exc}",
            ) from exc
        except Exception as exc:
            with contextlib.suppress(Exception):
                await client.disconnect()
            raise AppError.from_catalog(
                "TELEGRAM_AUTH", f"Không thể kết nối Telegram: {exc}"
            ) from exc

        self._client = client
        self._target = target
        session_file = Path(f"{session_str}.session")
        await asyncio.to_thread(self._chmod_session, session_file)

    @staticmethod
    def _chmod_session(session_file: Path) -> None:
        if session_file.exists():
            with contextlib.suppress(OSError):
                os.chmod(session_file, 0o600)

    async def disconnect(self) -> None:
        """Disconnect Telethon client cleanly."""
        if self._client is not None:
            with contextlib.suppress(Exception):
                await self._client.disconnect()
        self._client = None
        self._target = None

    def is_connected(self) -> bool:
        if self._client is None or self._target is None:
            return False
        return bool(self._client.is_connected())

    async def verify_target(self) -> dict[str, Any]:
        """Verify bot identity and posting permissions on target channel."""
        if not self.is_connected():
            await self.connect()
        assert self._client is not None and self._target is not None
        me = await self._client.get_me()
        can_post = True
        can_delete = False
        try:
            perms = await self._client.get_permissions(self._target, me)
            can_post = bool(
                getattr(perms, "post_messages", True) or getattr(perms, "is_admin", False)
            )
            can_delete = bool(getattr(perms, "delete_messages", False))
        except Exception as exc:
            logger.debug("Could not fetch bot permissions: %s", exc)
        return {
            "bot_username": getattr(me, "username", None) or str(getattr(me, "id", "bot")),
            "channel_title": getattr(self._target, "title", None)
            or str(self.settings.tg_channel_id),
            "channel_id": self.settings.tg_channel_id,
            "can_post": can_post,
            "can_delete": can_delete,
        }

    async def _publish_flood_wait(self, job_id: int, wait_until: str | None) -> None:
        if self.repo is not None:
            phase = "flood_wait" if wait_until is not None else None
            await self.repo.set_phase(job_id, phase, wait_until)
            if self.bus is not None:
                job = await self.repo.get_job(job_id)
                if job is not None:
                    self.bus.publish(
                        "job_update",
                        {
                            "job_id": job["id"],
                            "youtube_video_id": job["youtube_video_id"],
                            "status": job["status"],
                            "phase_detail": job["phase_detail"],
                            "wait_until": job["wait_until"],
                            "title": job["title"],
                            "channel_title": job["channel_title"],
                            "duration_sec": job["duration_sec"],
                            "error_code": job["error_code"],
                            "error_message": job["error_message"],
                            "telegram_link": job["telegram_link"],
                            "attempts": job["attempts"],
                            "next_attempt_at": job["next_attempt_at"],
                        },
                    )
                paused, pause_reason = await self.repo.is_paused()
                self.bus.publish(
                    "worker",
                    {
                        "state": "pausing" if paused else "busy",
                        "paused": paused,
                        "pause_reason": pause_reason,
                        "current_job_id": job_id,
                        "phase_detail": phase,
                        "wait_until": wait_until,
                        "consecutive_yt_blocks": 0,
                        "next_job_at": None,
                    },
                )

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
        """Send video file by path via Telethon with FloodWait and retry handling."""
        if not self.is_connected():
            await self.connect()
        assert self._client is not None and self._target is not None

        job_id = int(job["id"])
        is_streamable = bool(job.get("is_streamable", True))
        attributes = (
            [
                DocumentAttributeVideo(
                    duration=int(meta.duration),
                    w=meta.width,
                    h=meta.height,
                    supports_streaming=is_streamable,
                )
            ]
            if is_streamable
            else None
        )

        def _sync_progress(sent: int, total: int) -> None:
            if cancel_check():
                raise asyncio.CancelledError()
            progress_cb(int(sent), int(total))

        flood_retries = 0
        net_retries = 0
        while True:
            if cancel_check():
                raise asyncio.CancelledError()
            try:
                msg = await self._client.send_file(
                    self._target,
                    file=str(video_path),
                    caption=caption,
                    thumb=str(thumb_path) if thumb_path is not None else None,
                    supports_streaming=is_streamable,
                    force_document=not is_streamable,
                    part_size_kb=512,
                    attributes=attributes,
                    progress_callback=_sync_progress,
                )
                chat_id = int(self.settings.tg_channel_id or 0)
                msg_id = int(msg.id)
                link = build_message_link(chat_id, msg_id, self.settings.tg_channel_username)
                return UploadResult(chat_id=chat_id, message_id=msg_id, link=link)

            except asyncio.CancelledError:
                raise

            except (errors.FloodWaitError, errors.SlowModeWaitError) as exc:
                flood_retries += 1
                seconds = int(getattr(exc, "seconds", 0))
                if flood_retries > self.settings.tg_max_flood_retries:
                    raise AppError.from_catalog(
                        "UPLOAD_FAILED",
                        f"Vượt quá giới hạn chờ Telegram FloodWait ({seconds}s).",
                    ) from exc
                wait_sec = seconds + 2
                wait_until = _iso_after(wait_sec)
                logger.warning(
                    "Telegram FloodWait for job %d: sleeping %ds (attempt %d/%d)",
                    job_id,
                    wait_sec,
                    flood_retries,
                    self.settings.tg_max_flood_retries,
                )
                await self._publish_flood_wait(job_id, wait_until)
                try:
                    await _sleep_cancelable(wait_sec, cancel_check)
                finally:
                    with contextlib.suppress(Exception):
                        await self._publish_flood_wait(job_id, None)

            except _AUTH_ERRORS as exc:
                raise AppError.from_catalog("TELEGRAM_AUTH", f"Telegram auth error: {exc}") from exc

            except _SIZE_ERRORS as exc:
                raise AppError.from_catalog(
                    "FILE_TOO_LARGE", f"File too large for Telegram: {exc}"
                ) from exc

            except (ConnectionError, TimeoutError, OSError, errors.RPCError) as exc:
                net_retries += 1
                if net_retries > len(_NET_RETRY_DELAYS):
                    raise AppError.from_catalog(
                        "UPLOAD_FAILED", f"Telegram upload failed after retries: {exc}"
                    ) from exc
                delay = _NET_RETRY_DELAYS[net_retries - 1]
                logger.warning(
                    "Telegram network error for job %d (retry %d/3 in %ds): %s",
                    job_id,
                    net_retries,
                    delay,
                    exc,
                )
                await _sleep_cancelable(delay, cancel_check)


def get_uploader(
    settings: Settings,
    repo: Repo | None = None,
    bus: EventBus | None = None,
) -> Uploader:
    """Return configured Uploader implementation."""
    if settings.upload_backend == "dummy":
        from app.worker.dummy_uploader import DummyUploader

        return DummyUploader()
    return TelegramUploader(settings, repo=repo, bus=bus)
