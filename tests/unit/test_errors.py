"""Unit tests for ERROR_CATALOG (18 codes) and classify_ytdlp_error."""

from __future__ import annotations

import pytest

from app.errors import ERROR_CATALOG, AppError, classify_ytdlp_error

EXPECTED_CODES = {
    "VIDEO_UNAVAILABLE",
    "AGE_RESTRICTED",
    "MEMBERS_ONLY",
    "GEO_BLOCKED",
    "LIVE_NOT_ARCHIVABLE",
    "BOT_DETECTED",
    "IP_BLOCKED",
    "COOKIES_EXPIRED",
    "NO_COMPATIBLE_FORMAT",
    "FILE_TOO_LARGE",
    "INSUFFICIENT_DISK",
    "DOWNLOAD_FAILED",
    "MERGE_FAILED",
    "PROBE_FAILED",
    "UPLOAD_FAILED",
    "TELEGRAM_AUTH",
    "CANCELLED",
    "UNKNOWN",
}


def test_error_catalog_has_exact_18_codes() -> None:
    assert set(ERROR_CATALOG.keys()) == EXPECTED_CODES
    assert len(ERROR_CATALOG) == 18


@pytest.mark.parametrize(
    ("message", "expected_code", "expected_retryable", "expected_pause"),
    [
        (
            "ERROR: [youtube] abc: Private video. Sign in if you've been granted access",
            "VIDEO_UNAVAILABLE",
            False,
            None,
        ),
        ("This video has been removed by the uploader", "VIDEO_UNAVAILABLE", False, None),
        (
            "Sign in to confirm your age. This video may be inappropriate",
            "AGE_RESTRICTED",
            False,
            None,
        ),
        ("Join this channel to get access to members-only content", "MEMBERS_ONLY", False, None),
        (
            "Video unavailable. The uploader has not made this video available in your country",
            "GEO_BLOCKED",
            False,
            None,
        ),
        ("Premieres in 45 minutes", "LIVE_NOT_ARCHIVABLE", True, None),
        ("ERROR: is_live=true", "LIVE_NOT_ARCHIVABLE", True, None),
        ("Sign in to confirm you\u2019re not a bot", "BOT_DETECTED", True, None),
        ("Sign in to confirm you're not a bot", "BOT_DETECTED", True, None),
        ("HTTP Error 429: Too Many Requests", "IP_BLOCKED", True, None),
        ("HTTP Error 403: Forbidden", "IP_BLOCKED", True, None),
        (
            "The provided YouTube account cookies are no longer valid",
            "COOKIES_EXPIRED",
            False,
            "COOKIES_EXPIRED",
        ),
        ("Requested format is not available", "NO_COMPATIBLE_FORMAT", True, None),
        ("File is larger than max-filesize", "FILE_TOO_LARGE", False, None),
        ("OSError: [Errno 28] No space left on device", "INSUFFICIENT_DISK", True, None),
        ("Postprocessing: ffmpeg exited with code 1 error", "MERGE_FAILED", True, None),
        ("ERROR: Unable to download webpage: timed out", "DOWNLOAD_FAILED", True, None),
        ("Completely unexpected failure xyz", "UNKNOWN", True, None),
    ],
)
def test_classify_ytdlp_error(
    message: str,
    expected_code: str,
    expected_retryable: bool,
    expected_pause: str | None,
) -> None:
    err = classify_ytdlp_error(message)
    assert isinstance(err, AppError)
    assert err.code == expected_code
    assert err.retryable is expected_retryable
    assert err.auto_pause == expected_pause


@pytest.mark.parametrize(
    ("code", "retryable", "auto_pause"),
    [
        ("VIDEO_UNAVAILABLE", False, None),
        ("AGE_RESTRICTED", False, None),
        ("MEMBERS_ONLY", False, None),
        ("GEO_BLOCKED", False, None),
        ("LIVE_NOT_ARCHIVABLE", True, None),
        ("BOT_DETECTED", True, None),
        ("IP_BLOCKED", True, None),
        ("COOKIES_EXPIRED", False, "COOKIES_EXPIRED"),
        ("NO_COMPATIBLE_FORMAT", True, None),
        ("FILE_TOO_LARGE", False, None),
        ("INSUFFICIENT_DISK", True, None),
        ("DOWNLOAD_FAILED", True, None),
        ("MERGE_FAILED", True, None),
        ("PROBE_FAILED", True, None),
        ("UPLOAD_FAILED", True, None),
        ("TELEGRAM_AUTH", False, "TELEGRAM_AUTH"),
        ("CANCELLED", False, None),
        ("UNKNOWN", True, None),
    ],
)
def test_all_18_catalog_specs(code: str, retryable: bool, auto_pause: str | None) -> None:
    err = AppError.from_catalog(code, "msg")
    assert err.code == code
    assert err.retryable is retryable
    assert err.auto_pause == auto_pause
