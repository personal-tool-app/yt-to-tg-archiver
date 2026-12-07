"""YouTube cookies.txt settings endpoints (never exposing raw cookie values)."""

from __future__ import annotations

import asyncio
import contextlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile

from app.auth import require_auth
from app.db import utcnow_iso
from app.errors import AppError
from app.schemas import CookiesStatusOut

router = APIRouter(prefix="/api/settings", dependencies=[Depends(require_auth)])
_MAX_COOKIES_BYTES = 1024 * 1024


def _format_utc(ts: int) -> str:
    dt = datetime.fromtimestamp(ts, tz=UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_netscape_cookies(data: bytes) -> dict[str, Any]:
    """Validate Netscape cookies.txt format and extract YouTube cookie summary."""
    if len(data) > _MAX_COOKIES_BYTES:
        raise AppError("VALIDATION_ERROR", "Tệp cookies vượt quá 1 MB.", http_status=413)
    if b"\x00" in data:
        raise AppError(
            "COOKIES_INVALID",
            "Không phải file Netscape cookies.txt hoặc thiếu cookie youtube.com/google.com.",
            http_status=422,
        )
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if not lines:
        raise AppError(
            "COOKIES_INVALID",
            "Không phải file Netscape cookies.txt hoặc thiếu cookie youtube.com/google.com.",
            http_status=422,
        )

    first_non_empty = next((ln for ln in lines if ln.strip()), "")
    if (
        "Netscape HTTP Cookie File" not in first_non_empty
        and "HTTP Cookie File" not in first_non_empty
    ):
        raise AppError(
            "COOKIES_INVALID",
            "Không phải file Netscape cookies.txt hoặc thiếu cookie youtube.com/google.com.",
            http_status=422,
        )

    yt_count = 0
    expiries: list[int] = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split("\t")
        if len(parts) != 7:
            continue
        domain = parts[0].lower().lstrip(".")
        if (
            domain == "youtube.com"
            or domain.endswith(".youtube.com")
            or domain == "google.com"
            or domain.endswith(".google.com")
        ):
            yt_count += 1
            try:
                exp = int(parts[4])
                if exp > 0:
                    expiries.append(exp)
            except ValueError:
                pass

    if yt_count == 0:
        raise AppError(
            "COOKIES_INVALID",
            "Không phải file Netscape cookies.txt hoặc thiếu cookie youtube.com/google.com.",
            http_status=422,
        )

    now_epoch = int(datetime.now(UTC).timestamp())
    earliest = min(expiries) if expiries else None
    return {
        "youtube_cookie_count": yt_count,
        "earliest_expiry": _format_utc(earliest) if earliest is not None else None,
        "expired": bool(earliest is not None and earliest <= now_epoch),
    }


def _read_cookies_file_summary(path: Path) -> tuple[bool, int, dict[str, Any]]:
    if not path.is_file():
        return False, 0, {"youtube_cookie_count": 0, "earliest_expiry": None, "expired": False}
    data = path.read_bytes()
    try:
        parsed = parse_netscape_cookies(data)
    except AppError:
        parsed = {"youtube_cookie_count": 0, "earliest_expiry": None, "expired": False}
    return True, len(data), parsed


def _write_cookies_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".cookies.tmp.{os.getpid()}"
    tmp_path.write_bytes(data)
    with contextlib.suppress(OSError):
        os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, path)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


@router.get("/cookies", response_model=CookiesStatusOut)
async def get_cookies_status(request: Request) -> CookiesStatusOut:
    settings = request.app.state.settings
    repo = request.app.state.repo
    exists, size_bytes, parsed = await asyncio.to_thread(
        _read_cookies_file_summary, settings.cookies_file
    )
    updated_at = (await repo.get_state("cookies_updated_at") or None) if exists else None
    return CookiesStatusOut(
        exists=exists,
        size_bytes=size_bytes,
        updated_at=updated_at,
        youtube_cookie_count=parsed["youtube_cookie_count"],
        earliest_expiry=parsed["earliest_expiry"],
        expired=parsed["expired"],
    )


@router.put("/cookies", response_model=CookiesStatusOut)
async def upload_cookies(
    request: Request,
    file: Annotated[UploadFile, File(...)],
) -> CookiesStatusOut:
    data = await file.read(_MAX_COOKIES_BYTES + 1)
    parsed = parse_netscape_cookies(data)

    settings = request.app.state.settings
    repo = request.app.state.repo
    await asyncio.to_thread(_write_cookies_atomic, settings.cookies_file, data)
    now = utcnow_iso()
    await repo.set_state("cookies_updated_at", now)
    return CookiesStatusOut(
        exists=True,
        size_bytes=len(data),
        updated_at=now,
        youtube_cookie_count=parsed["youtube_cookie_count"],
        earliest_expiry=parsed["earliest_expiry"],
        expired=parsed["expired"],
    )


@router.delete("/cookies", status_code=204)
async def delete_cookies(request: Request) -> Response:
    settings = request.app.state.settings
    repo = request.app.state.repo
    await asyncio.to_thread(lambda: settings.cookies_file.unlink(missing_ok=True))
    await repo.set_state("cookies_updated_at", "")
    return Response(status_code=204)
