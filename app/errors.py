"""Application error definitions, catalog of 18 job error codes, and yt-dlp classifier."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


@dataclass(frozen=True)
class ErrorSpec:
    """Metadata describing how a job error code behaves."""

    code: str
    retryable: bool
    auto_pause: str | None = None
    max_retries_override: int | None = None


ERROR_CATALOG: dict[str, ErrorSpec] = {
    "VIDEO_UNAVAILABLE": ErrorSpec("VIDEO_UNAVAILABLE", retryable=False),
    "AGE_RESTRICTED": ErrorSpec("AGE_RESTRICTED", retryable=False),
    "MEMBERS_ONLY": ErrorSpec("MEMBERS_ONLY", retryable=False),
    "GEO_BLOCKED": ErrorSpec("GEO_BLOCKED", retryable=False),
    "LIVE_NOT_ARCHIVABLE": ErrorSpec("LIVE_NOT_ARCHIVABLE", retryable=True),
    "BOT_DETECTED": ErrorSpec("BOT_DETECTED", retryable=True),
    "IP_BLOCKED": ErrorSpec("IP_BLOCKED", retryable=True),
    "COOKIES_EXPIRED": ErrorSpec("COOKIES_EXPIRED", retryable=False, auto_pause="COOKIES_EXPIRED"),
    "NO_COMPATIBLE_FORMAT": ErrorSpec(
        "NO_COMPATIBLE_FORMAT", retryable=True, max_retries_override=1
    ),
    "FILE_TOO_LARGE": ErrorSpec("FILE_TOO_LARGE", retryable=False),
    "INSUFFICIENT_DISK": ErrorSpec("INSUFFICIENT_DISK", retryable=True),
    "DOWNLOAD_FAILED": ErrorSpec("DOWNLOAD_FAILED", retryable=True),
    "MERGE_FAILED": ErrorSpec("MERGE_FAILED", retryable=True),
    "PROBE_FAILED": ErrorSpec("PROBE_FAILED", retryable=True),
    "UPLOAD_FAILED": ErrorSpec("UPLOAD_FAILED", retryable=True),
    "TELEGRAM_AUTH": ErrorSpec("TELEGRAM_AUTH", retryable=False, auto_pause="TELEGRAM_AUTH"),
    "CANCELLED": ErrorSpec("CANCELLED", retryable=False),
    "UNKNOWN": ErrorSpec("UNKNOWN", retryable=True),
}


class AppError(Exception):
    """Structured error carrying API/job code, message, HTTP status, and retry metadata."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 400,
        retryable: bool | None = None,
        auto_pause: str | None = None,
    ) -> None:
        super().__init__(message)
        spec = ERROR_CATALOG.get(code)
        self.code = code
        self.message = message[:1000]
        self.http_status = http_status
        self.retryable = (spec.retryable if spec else False) if retryable is None else retryable
        self.auto_pause = (spec.auto_pause if spec else None) if auto_pause is None else auto_pause

    @classmethod
    def from_catalog(cls, code: str, message: str, *, http_status: int = 400) -> AppError:
        """Create an AppError populated with retry/auto_pause rules from ERROR_CATALOG."""
        spec = ERROR_CATALOG.get(code, ERROR_CATALOG["UNKNOWN"])
        return cls(
            spec.code,
            message,
            http_status=http_status,
            retryable=spec.retryable,
            auto_pause=spec.auto_pause,
        )


def classify_ytdlp_error(message: str) -> AppError:
    """Classify a yt-dlp error message into one of the SRS §4 error codes."""
    raw = (message or "").strip()
    norm = raw.replace("\u2019", "'").replace("\u2018", "'").lower()

    if "cookies are no longer valid" in norm or ("account cookies" in norm and "rotated" in norm):
        return AppError.from_catalog("COOKIES_EXPIRED", raw or "Cookies are no longer valid")

    if "sign in to confirm you" in norm and "not a bot" in norm:
        return AppError.from_catalog("BOT_DETECTED", raw or "Bot verification required")

    if "http error 429" in norm or "too many requests" in norm or "http error 403" in norm:
        return AppError.from_catalog("IP_BLOCKED", raw or "YouTube rate limited / 403")

    if (
        "sign in to confirm your age" in norm
        or "age-restricted" in norm
        or "age restricted" in norm
    ):
        return AppError.from_catalog("AGE_RESTRICTED", raw or "Age-restricted video")

    if "join this channel" in norm or "members-only" in norm or "members only" in norm:
        return AppError.from_catalog("MEMBERS_ONLY", raw or "Members-only video")

    if (
        "not available in your country" in norm
        or "not made this video available in your country" in norm
        or "blocked it in your country" in norm
    ):
        return AppError.from_catalog("GEO_BLOCKED", raw or "Geo-blocked video")

    if (
        "is_live=true" in norm
        or "premieres in" in norm
        or "live event will begin" in norm
        or "this live stream recording is not available" in norm
    ):
        return AppError.from_catalog("LIVE_NOT_ARCHIVABLE", raw or "Live/upcoming event")

    if (
        "private video" in norm
        or "video unavailable" in norm
        or "has been removed" in norm
        or "account associated with this video has been terminated" in norm
        or "this video is not available" in norm
    ):
        return AppError.from_catalog("VIDEO_UNAVAILABLE", raw or "Video unavailable")

    if "requested format is not available" in norm or "no compatible format" in norm:
        return AppError.from_catalog("NO_COMPATIBLE_FORMAT", raw or "Requested format unavailable")

    if "larger than max-filesize" in norm or "max_filesize" in norm:
        return AppError.from_catalog("FILE_TOO_LARGE", raw or "File exceeds max size")

    if "no space left on device" in norm or "insufficient disk" in norm:
        return AppError.from_catalog("INSUFFICIENT_DISK", raw or "Insufficient disk space")

    if "ffmpeg" in norm and ("error" in norm or "failed" in norm or "postprocessing" in norm):
        return AppError.from_catalog("MERGE_FAILED", raw or "ffmpeg merge failed")

    if any(
        tok in norm
        for tok in (
            "timed out",
            "timeout",
            "connection",
            "network",
            "http error",
            "unable to download",
            "fragment",
            "socket",
            "eof",
            "reset by peer",
        )
    ):
        return AppError.from_catalog("DOWNLOAD_FAILED", raw or "Download failed")

    return AppError.from_catalog("UNKNOWN", raw or "Unknown error")


async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    """Serialize AppError as standard JSON error envelope."""
    return JSONResponse(
        status_code=exc.http_status,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Serialize FastAPI request validation errors using VALIDATION_ERROR code."""
    details = exc.errors()
    msg = details[0].get("msg", "Dữ liệu không hợp lệ.") if details else "Dữ liệu không hợp lệ."
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "VALIDATION_ERROR", "message": str(msg)}},
    )
