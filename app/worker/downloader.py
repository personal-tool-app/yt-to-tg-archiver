"""yt-dlp metadata fetching, pure format selection, and guarded downloading."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.errors import AppError


@dataclass(frozen=True)
class FormatPlan:
    """Selected format combination and size/container plan."""

    format_id: str
    height: int
    est_bytes: int | None
    merge_ext: str
    is_streamable: bool


def _estimate_stream_bytes(fmt: dict[str, Any], duration: float) -> int | None:
    fs = fmt.get("filesize")
    if fs is not None and fs > 0:
        return int(fs)
    fsa = fmt.get("filesize_approx")
    if fsa is not None and fsa > 0:
        return int(fsa)
    tbr = fmt.get("tbr")
    if tbr and duration > 0:
        return int(float(tbr) * 1000 / 8 * float(duration))
    return None


def _check_fit(
    est: int | None,
    *,
    max_bytes: int,
    free_bytes: int,
    safety_bytes: int,
    reasons: set[str],
) -> bool:
    if est is not None and est > max_bytes:
        reasons.add("FILE_TOO_LARGE")
        return False
    if est is not None and (est * 2.1 + safety_bytes) > free_bytes:
        reasons.add("INSUFFICIENT_DISK")
        return False
    if est is None and free_bytes < (2 * max_bytes + safety_bytes):
        reasons.add("INSUFFICIENT_DISK")
        return False
    return True


def _fallback_non_h264(
    fmts: Sequence[dict[str, Any]],
    *,
    duration: float,
    max_bytes: int,
    free_bytes: int,
    safety_bytes: int,
) -> FormatPlan:
    any_audios = [
        f for f in fmts if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")
    ]
    best_audio = max(
        any_audios,
        key=lambda f: (
            1 if (f.get("abr") or 0) <= 160 else 0,
            f.get("language_preference") if f.get("language_preference") is not None else -1,
            f.get("abr") or 0,
        ),
        default=None,
    )
    any_video_only = [
        f
        for f in fmts
        if f.get("vcodec") not in (None, "none")
        and f.get("acodec") in (None, "none")
        and f.get("height")
        and int(f["height"]) <= 480
    ]
    any_prog = [
        f
        for f in fmts
        if f.get("vcodec") not in (None, "none")
        and f.get("acodec") not in (None, "none")
        and f.get("height")
        and int(f["height"]) <= 480
    ]

    reasons: set[str] = set()
    if any_video_only and best_audio:
        for v in sorted(
            any_video_only,
            key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)),
            reverse=True,
        ):
            sv = _estimate_stream_bytes(v, duration)
            sa = _estimate_stream_bytes(best_audio, duration)
            est = (sv + sa) if (sv is not None and sa is not None) else None
            if _check_fit(
                est,
                max_bytes=max_bytes,
                free_bytes=free_bytes,
                safety_bytes=safety_bytes,
                reasons=reasons,
            ):
                return FormatPlan(
                    format_id=f"{v['format_id']}+{best_audio['format_id']}",
                    height=int(v["height"]),
                    est_bytes=est,
                    merge_ext="mkv",
                    is_streamable=False,
                )

    for p in sorted(
        any_prog,
        key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)),
        reverse=True,
    ):
        est = _estimate_stream_bytes(p, duration)
        if _check_fit(
            est,
            max_bytes=max_bytes,
            free_bytes=free_bytes,
            safety_bytes=safety_bytes,
            reasons=reasons,
        ):
            return FormatPlan(
                format_id=str(p["format_id"]),
                height=int(p["height"]),
                est_bytes=est,
                merge_ext="mkv",
                is_streamable=False,
            )

    if reasons:
        code = "INSUFFICIENT_DISK" if reasons == {"INSUFFICIENT_DISK"} else "FILE_TOO_LARGE"
        raise AppError.from_catalog(code, f"Fallback format rejected: {code}")
    raise AppError.from_catalog("NO_COMPATIBLE_FORMAT", "Không có định dạng video phù hợp.")


def choose_format(
    info: dict[str, Any],
    *,
    ladder: Sequence[int],
    max_bytes: int,
    free_bytes: int,
    safety_bytes: int,
) -> FormatPlan:
    """Pure resolution-ladder format selector enforcing size and disk limits."""
    fmts: Sequence[dict[str, Any]] = info.get("formats") or []
    dur = float(info.get("duration") or 0)

    audios = [
        f
        for f in fmts
        if f.get("vcodec") == "none"
        and (f.get("acodec") or "").startswith("mp4a")
        and f.get("ext") == "m4a"
        and (f.get("abr") or 0) <= 160
    ]
    audio = max(
        audios,
        key=lambda f: (
            f.get("language_preference") if f.get("language_preference") is not None else -1,
            f.get("abr") or 0,
        ),
        default=None,
    )
    avc_v = [
        f
        for f in fmts
        if (f.get("vcodec") or "").startswith("avc1")
        and f.get("acodec") in (None, "none")
        and f.get("height")
    ]
    prog = [
        f
        for f in fmts
        if (f.get("vcodec") or "").startswith("avc1")
        and (f.get("acodec") or "").startswith("mp4a")
        and f.get("height")
    ]

    reasons: set[str] = set()
    for h in ladder:
        cands = [f for f in avc_v if int(f["height"]) <= h]
        if cands and audio:
            v = max(cands, key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)))
            sv = _estimate_stream_bytes(v, dur)
            sa = _estimate_stream_bytes(audio, dur)
            est = (sv + sa) if (sv is not None and sa is not None) else None
            fid = f"{v['format_id']}+{audio['format_id']}"
        else:
            pc = [f for f in prog if int(f["height"]) <= h]
            if not pc:
                continue
            v = max(pc, key=lambda f: (int(f["height"]), float(f.get("tbr") or 0)))
            est = _estimate_stream_bytes(v, dur)
            fid = str(v["format_id"])

        if _check_fit(
            est,
            max_bytes=max_bytes,
            free_bytes=free_bytes,
            safety_bytes=safety_bytes,
            reasons=reasons,
        ):
            return FormatPlan(
                format_id=fid,
                height=int(v["height"]),
                est_bytes=est,
                merge_ext="mp4",
                is_streamable=True,
            )

    if reasons:
        code = "INSUFFICIENT_DISK" if reasons == {"INSUFFICIENT_DISK"} else "FILE_TOO_LARGE"
        raise AppError.from_catalog(code, f"No H.264 ladder tier fits: {code}")

    return _fallback_non_h264(
        fmts,
        duration=dur,
        max_bytes=max_bytes,
        free_bytes=free_bytes,
        safety_bytes=safety_bytes,
    )
