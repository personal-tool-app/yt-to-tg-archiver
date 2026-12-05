"""Automated UI rule and WCAG contrast enforcement per UI_DESIGN_RULES.md §9.4."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = ROOT / "app" / "templates"
APP_JS = ROOT / "app" / "static" / "app.js"

DEFAULT_TW_COLOR_RE = re.compile(
    r"\b(?:bg|text|border|ring|fill|stroke|from|via|to|divide|placeholder|outline|decoration|accent)"
    r"-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|"
    r"blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b"
)
FORBIDDEN_CLASSES = (
    "bg-gradient-",
    "bg-clip-text",
    "text-transparent",
    "backdrop-blur",
    "backdrop-filter",
    "shadow-xl",
    "shadow-2xl",
    "drop-shadow",
    "rounded-3xl",
    "uppercase",
    "tracking-wide",
    "tracking-wider",
    "tracking-widest",
    "font-black",
    "animate-",
)
SMALL_TEXT_RE = re.compile(r"\b(?:text-xs|text-\[(?:[1-9]|1[0-3])px\])\b")
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
FORBIDDEN_JS_CALLS_RE = re.compile(r"(?<![A-Za-z0-9_.])(?:confirm|alert|prompt)\(")
VISIBLE_JARGON_RE = re.compile(
    r"\b(job|worker|queue|enqueue|payload|pipeline|sse|floodwait|cooldown)\b",
    re.IGNORECASE,
)


def _strip_code_and_tags(html: str) -> str:
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"\{%.*?%\}", " ", text, flags=re.DOTALL)
    text = re.sub(r"\{\{.*?\}\}", " ", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return text


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = _rel_luminance(c1), _rel_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_templates_and_js_comply_with_ui_design_rules() -> None:
    template_files = sorted(TEMPLATES_DIR.rglob("*.html"))
    assert template_files, "Expected HTML templates"
    assert APP_JS.is_file()

    js_text = APP_JS.read_text(encoding="utf-8")
    assert len(js_text.splitlines()) <= 300, "app.js must be <= 300 lines"
    assert not FORBIDDEN_JS_CALLS_RE.search(js_text), "window confirm/alert/prompt forbidden"

    for path in [*template_files, APP_JS]:
        content = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()

        assert not DEFAULT_TW_COLOR_RE.search(content), f"Default Tailwind color in {rel}"
        for cls in FORBIDDEN_CLASSES:
            assert cls not in content, f"Forbidden class '{cls}' in {rel}"
        assert not SMALL_TEXT_RE.search(content), f"Font size < 14px in {rel}"
        assert not EMOJI_RE.search(content), f"Emoji found in {rel}"
        assert "→" not in content, f"Arrow found in {rel}"
        assert "·" not in content, f"Middle dot found in {rel}"
        assert " — " not in content, f"Spaced em-dash found in {rel}"

        if path != APP_JS:
            assert "|safe" not in content, f"|safe forbidden in {rel}"
            if rel != "app/templates/partials/job_detail.html":
                assert "font-mono" not in content, (
                    f"font-mono only allowed in job_detail.html ({rel})"
                )
            visible = _strip_code_and_tags(content)
            match = VISIBLE_JARGON_RE.search(visible)
            assert match is None, f"Forbidden visible jargon '{match.group(0)}' in {rel}"


def test_wcag_contrast_ratios() -> None:
    text_pairs = [
        ("#1F2B2D", "#F4F7F6"),  # ink on page
        ("#1F2B2D", "#FFFFFF"),  # ink on surface
        ("#5A6B6E", "#F4F7F6"),  # muted on page
        ("#FFFFFF", "#13766F"),  # white on brand
        ("#FFFFFF", "#B3382A"),  # white on danger
        ("#6B4700", "#FFF3DC"),  # attention ink on bg
        ("#4D5A5C", "#ECEFEF"),  # pending
        ("#1F5C93", "#E3EEF8"),  # downloading
        ("#7A5200", "#FBEFD2"),  # uploading
        ("#25693A", "#E0F2E4"),  # done
        ("#A23220", "#FBE4DF"),  # failed
    ]
    for fg, bg in text_pairs:
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 4.5, f"Contrast {fg} on {bg} is {ratio:.2f} < 4.5"

    ui_pairs = [
        ("#789090", "#FFFFFF"),  # edge on surface
        ("#13766F", "#DAE3E1"),  # brand progress fill on line track
    ]
    for fg, bg in ui_pairs:
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 3.0, f"UI component contrast {fg} on {bg} is {ratio:.2f} < 3.0"
