"""Unit tests enforcing UI_DESIGN_RULES.md §9.4 on app/ui_copy.py."""

from __future__ import annotations

import re

from app.errors import ERROR_CATALOG
from app.ui_copy import (
    ERROR_COPY,
    PAUSE_REASON_COPY,
    PHASE_LABEL,
    STATUS_LABEL,
    TOAST_COPY,
    UI_STRINGS,
    WORKER_STATE_LABEL,
    copy_bundle,
    error_copy,
)

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
FORBIDDEN_WORDS_RE = re.compile(
    r"\b(job|worker|queue|enqueue|payload|pipeline|sse|floodwait|cooldown|xin lỗi|rất tiếc|oops)\b",
    re.IGNORECASE,
)


def _iter_strings(obj: object) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_iter_strings(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_iter_strings(v))
    return out


def test_ui_copy_completeness() -> None:
    assert set(ERROR_COPY.keys()) == set(ERROR_CATALOG.keys())
    assert len(ERROR_COPY) == 18
    assert set(PAUSE_REASON_COPY.keys()) == {
        "USER",
        "LOW_DISK",
        "YOUTUBE_BLOCKED",
        "COOKIES_EXPIRED",
        "TELEGRAM_AUTH",
    }
    assert set(STATUS_LABEL.keys()) == {"pending", "downloading", "uploading", "done", "failed"}
    assert set(WORKER_STATE_LABEL.keys()) == {"idle", "busy", "cooldown", "pausing", "paused"}
    assert set(PHASE_LABEL.keys()) == {
        "extracting",
        "merging",
        "probing",
        "thumbnail",
        "flood_wait",
        "downloading",
        "uploading",
    }
    assert error_copy(None) == ERROR_COPY["UNKNOWN"]
    assert error_copy("NONEXISTENT") == ERROR_COPY["UNKNOWN"]
    assert error_copy("BOT_DETECTED") == ERROR_COPY["BOT_DETECTED"]


def test_ui_copy_tone_and_forbidden_patterns() -> None:
    bundle = copy_bundle()
    for code, entry in ERROR_COPY.items():
        assert len(entry["title"]) <= 60, f"{code} title too long"
        assert entry["what"]
        assert entry["hint"]

    for code, entry in PAUSE_REASON_COPY.items():
        assert len(entry["title"]) <= 60, f"{code} pause title too long"

    for s in _iter_strings([bundle, TOAST_COPY, UI_STRINGS]):
        assert "!" not in s, f"Exclamation mark in: {s}"
        assert "·" not in s, f"Middle dot in: {s}"
        assert " — " not in s, f"Spaced em-dash in: {s}"
        assert "→" not in s, f"Arrow in: {s}"
        assert not EMOJI_RE.search(s), f"Emoji in: {s}"
        assert not FORBIDDEN_WORDS_RE.search(s), f"Forbidden term in: {s}"
