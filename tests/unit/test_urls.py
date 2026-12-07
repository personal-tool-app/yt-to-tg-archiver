"""Unit tests for YouTube URL classification, normalization, and SSRF rejection."""

from __future__ import annotations

import pytest

from app.errors import AppError
from app.urls import classify_line, parse_input


@pytest.mark.parametrize(
    ("raw", "expected_kind", "expected_id", "expected_url"),
    [
        # Video URLs (FR-03)
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "video",
            "dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "http://youtube.com/watch?v=dQw4w9WgXcQ",
            "video",
            "dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
            "video",
            "dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ&si=abc123",
            "video",
            "dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/watch?v=abcdefghijk&list=PLxyz123456&index=3&pp=gAQB",
            "video",
            "abcdefghijk",
            "https://www.youtube.com/watch?v=abcdefghijk",
        ),
        (
            "https://youtu.be/dQw4w9WgXcQ?t=10&si=xyz",
            "video",
            "dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/shorts/AbCdEfGhI_1",
            "video",
            "AbCdEfGhI_1",
            "https://www.youtube.com/watch?v=AbCdEfGhI_1",
        ),
        (
            "https://www.youtube.com/live/AbCdEfGhI-2?feature=share",
            "video",
            "AbCdEfGhI-2",
            "https://www.youtube.com/watch?v=AbCdEfGhI-2",
        ),
        (
            "https://www.youtube.com/embed/AbCdEfGhI-3",
            "video",
            "AbCdEfGhI-3",
            "https://www.youtube.com/watch?v=AbCdEfGhI-3",
        ),
        ("dQw4w9WgXcQ", "video", "dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        (
            "youtube.com/watch?v=dQw4w9WgXcQ",
            "video",
            "dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        # Playlist URLs
        (
            "https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf",
            "playlist",
            None,
            "https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf",
        ),
        # Channel URLs (canonicalized without tab)
        (
            "https://www.youtube.com/@mychannel",
            "channel",
            None,
            "https://www.youtube.com/@mychannel",
        ),
        (
            "https://www.youtube.com/@my.channel/videos",
            "channel",
            None,
            "https://www.youtube.com/@my.channel",
        ),
        (
            "https://www.youtube.com/@mychannel/shorts",
            "channel",
            None,
            "https://www.youtube.com/@mychannel",
        ),
        (
            "https://www.youtube.com/@mychannel/streams",
            "channel",
            None,
            "https://www.youtube.com/@mychannel",
        ),
        (
            "https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw/videos",
            "channel",
            None,
            "https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw",
        ),
        (
            "https://www.youtube.com/c/MyCustomChannel/featured",
            "channel",
            None,
            "https://www.youtube.com/c/MyCustomChannel",
        ),
        (
            "https://www.youtube.com/user/LegacyUser",
            "channel",
            None,
            "https://www.youtube.com/user/LegacyUser",
        ),
        # Invalid / SSRF / malicious URLs (NFR-15)
        ("", "invalid", None, None),
        ("linh tinh khong phai url", "invalid", None, None),
        ("shortid", "invalid", None, None),
        ("https://evil.com/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("http://127.0.0.1:8080/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("http://169.254.169.254/latest/meta-data/", "invalid", None, None),
        ("ftp://www.youtube.com/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("javascript:alert(1)", "invalid", None, None),
        ("https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("https://www.youtube.com:8443/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("https://www.youtube.com:abc/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("https://www.youtube.com:99999/watch?v=dQw4w9WgXcQ", "invalid", None, None),
        ("https://www.youtube.com/watch?v=bad", "invalid", None, None),
        ("https://youtu.be/@mychannel", "invalid", None, None),
        ("https://www.youtube.com/playlist?list=short", "invalid", None, None),
    ],
)
def test_classify_line(
    raw: str,
    expected_kind: str,
    expected_id: str | None,
    expected_url: str | None,
) -> None:
    res = classify_line(raw)
    assert res.kind == expected_kind
    assert res.video_id == expected_id
    assert res.canonical_url == expected_url


def test_parse_input_dedup_and_preserves_order() -> None:
    text = """
    https://youtu.be/dQw4w9WgXcQ?t=10
    
    https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1234567890
    dQw4w9WgXcQ
    https://www.youtube.com/@chan/videos
    https://www.youtube.com/@chan/shorts
    not a link
    https://www.youtube.com/shorts/AbCdEfGhI_1
    """
    items, invalid = parse_input(text)
    assert [i.kind for i in items] == ["video", "channel", "video"]
    assert [i.canonical_url for i in items] == [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/@chan",
        "https://www.youtube.com/watch?v=AbCdEfGhI_1",
    ]
    assert invalid == ["not a link"]


def test_parse_input_max_lines_enforced() -> None:
    text = "\n".join(f"https://youtu.be/AbCdEfGh{i:03d}" for i in range(6))
    with pytest.raises(AppError) as exc_info:
        parse_input(text, max_lines=5)
    assert exc_info.value.code == "VALIDATION_ERROR"
    assert exc_info.value.http_status == 400
