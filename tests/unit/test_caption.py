"""Unit tests for Telegram caption builder."""

from __future__ import annotations

from app.worker.media import build_caption, normalize_upload_date


def test_normalize_upload_date() -> None:
    assert normalize_upload_date("20210314") == "2021-03-14"
    assert normalize_upload_date("2021-03-14") == "2021-03-14"
    assert normalize_upload_date("") is None
    assert normalize_upload_date("invalid") is None


def test_build_caption_full_and_missing_fields() -> None:
    cap = build_caption("Minecraft #1", "20210314", "My Channel", "dQw4w9WgXcQ")
    assert cap == (
        "Minecraft #1\n\n"
        "📅 2021-03-14   📺 My Channel\n"
        "🔗 https://www.youtube.com/watch?v=dQw4w9WgXcQ\n"
        "#yt_dQw4w9WgXcQ"
    )
    assert len(cap) <= 1024

    cap_minimal = build_caption(None, None, None, "dQw4w9WgXcQ")
    assert cap_minimal == (
        "Video dQw4w9WgXcQ\n\n🔗 https://www.youtube.com/watch?v=dQw4w9WgXcQ\n#yt_dQw4w9WgXcQ"
    )


def test_build_caption_truncates_long_title_under_1024() -> None:
    long_title = "A" * 1500
    cap = build_caption(long_title, "20261204", "Long Channel Name", "dQw4w9WgXcQ")
    assert len(cap) <= 1024
    assert "…" in cap
    assert cap.endswith("#yt_dQw4w9WgXcQ")
