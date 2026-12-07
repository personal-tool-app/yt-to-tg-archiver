"""Pure YouTube URL classification, normalization, and SSRF allowlist validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import parse_qs, urlparse

from app.errors import AppError

ALLOWED_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    }
)
YOUTUBE_HOSTS_WITH_CHANNEL = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
    }
)
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,128}$")
HANDLE_RE = re.compile(r"^@[A-Za-z0-9._-]{2,100}$")
NAME_RE = re.compile(r"^[A-Za-z0-9._%-]{1,120}$")
CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{10,64}$")
ALLOWED_TABS = frozenset(
    {"videos", "shorts", "streams", "live", "featured", "playlists", "releases"}
)


@dataclass(frozen=True)
class ParsedLine:
    """Result of classifying one input line."""

    kind: Literal["video", "playlist", "channel", "invalid"]
    video_id: str | None = None
    canonical_url: str | None = None
    raw: str = ""


def _invalid(raw: str) -> ParsedLine:
    return ParsedLine(kind="invalid", raw=raw)


def _canonical_video(video_id: str, raw: str) -> ParsedLine:
    return ParsedLine(
        kind="video",
        video_id=video_id,
        canonical_url=f"https://www.youtube.com/watch?v={video_id}",
        raw=raw,
    )


def classify_line(line: str) -> ParsedLine:
    """Classify and normalize a single line into video, playlist, channel, or invalid."""
    raw = line.strip()
    if not raw or any(ch.isspace() for ch in raw):
        return _invalid(raw)

    if VIDEO_ID_RE.fullmatch(raw):
        return _canonical_video(raw, raw)

    candidate = raw
    if "://" not in candidate and any(candidate.lower().startswith(f"{h}/") for h in ALLOWED_HOSTS):
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https"):
        return _invalid(raw)
    try:
        port = parsed.port
    except ValueError:
        return _invalid(raw)
    if parsed.username or parsed.password or port is not None:
        return _invalid(raw)

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        return _invalid(raw)

    segments = [seg for seg in parsed.path.split("/") if seg]
    qs = parse_qs(parsed.query, keep_blank_values=False)

    if host == "youtu.be":
        if len(segments) == 1 and VIDEO_ID_RE.fullmatch(segments[0]):
            return _canonical_video(segments[0], raw)
        return _invalid(raw)

    # youtube.com / www. / m. / music.
    if segments == ["watch"] or (not segments and "v" in qs):
        vid_list = qs.get("v", [])
        if len(vid_list) == 1 and VIDEO_ID_RE.fullmatch(vid_list[0]):
            return _canonical_video(vid_list[0], raw)
        return _invalid(raw)

    if len(segments) == 2 and segments[0] in ("shorts", "live", "embed", "v"):
        if VIDEO_ID_RE.fullmatch(segments[1]):
            return _canonical_video(segments[1], raw)
        return _invalid(raw)

    if segments == ["playlist"]:
        list_ids = qs.get("list", [])
        if len(list_ids) == 1 and PLAYLIST_ID_RE.fullmatch(list_ids[0]):
            return ParsedLine(
                kind="playlist",
                canonical_url=f"https://www.youtube.com/playlist?list={list_ids[0]}",
                raw=raw,
            )
        return _invalid(raw)

    if host in YOUTUBE_HOSTS_WITH_CHANNEL and segments:
        if HANDLE_RE.fullmatch(segments[0]) and (
            len(segments) == 1 or (len(segments) == 2 and segments[1].lower() in ALLOWED_TABS)
        ):
            return ParsedLine(
                kind="channel",
                canonical_url=f"https://www.youtube.com/{segments[0]}",
                raw=raw,
            )

        if (
            segments[0] == "channel"
            and len(segments) in (2, 3)
            and CHANNEL_ID_RE.fullmatch(segments[1])
            and (len(segments) == 2 or segments[2].lower() in ALLOWED_TABS)
        ):
            return ParsedLine(
                kind="channel",
                canonical_url=f"https://www.youtube.com/channel/{segments[1]}",
                raw=raw,
            )

        if (
            segments[0] in ("c", "user")
            and len(segments) in (2, 3)
            and NAME_RE.fullmatch(segments[1])
            and (len(segments) == 2 or segments[2].lower() in ALLOWED_TABS)
        ):
            return ParsedLine(
                kind="channel",
                canonical_url=f"https://www.youtube.com/{segments[0]}/{segments[1]}",
                raw=raw,
            )

    return _invalid(raw)


def parse_input(text: str, max_lines: int = 5000) -> tuple[list[ParsedLine], list[str]]:
    """Parse multiline user input into deduplicated valid items and invalid raw lines."""
    non_empty = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(non_empty) > max_lines:
        raise AppError(
            "VALIDATION_ERROR",
            f"Vượt quá giới hạn {max_lines} dòng mỗi lần thêm.",
            http_status=400,
        )

    items: list[ParsedLine] = []
    invalid_lines: list[str] = []
    seen_keys: set[str] = set()

    for line in non_empty:
        parsed = classify_line(line)
        if parsed.kind == "invalid":
            invalid_lines.append(line)
            continue
        dedup_key = (
            f"video:{parsed.video_id}"
            if parsed.kind == "video"
            else f"{parsed.kind}:{parsed.canonical_url}"
        )
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        items.append(parsed)

    return items, invalid_lines
