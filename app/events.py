"""In-memory EventBus, SSE serialization, and throttled ProgressReporter."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.db import utcnow_iso
from app.errors import AppError


@dataclass(frozen=True)
class SSEEvent:
    """Single server-sent event queued for connected clients."""

    id: int
    event: str
    data: dict[str, Any]


def format_sse(event: str, data: dict[str, Any], event_id: int) -> str:
    """Format an SSE frame with id, event, and single-line JSON data."""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event_id}\nevent: {event}\ndata: {payload}\n\n"


class EventBus:
    """Bounded fan-out pub/sub bus for SSE clients."""

    def __init__(self, *, max_clients: int = 5, queue_size: int = 200) -> None:
        self.max_clients = max_clients
        self.queue_size = queue_size
        self._clients: set[asyncio.Queue[SSEEvent | None]] = set()
        self._next_id = 0

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def subscribe(self) -> asyncio.Queue[SSEEvent | None]:
        """Register a new SSE subscriber queue or raise 503 SSE_LIMIT."""
        if len(self._clients) >= self.max_clients:
            raise AppError(
                "SSE_LIMIT",
                "Đã đạt giới hạn kết nối theo dõi trực tiếp.",
                http_status=503,
            )
        q: asyncio.Queue[SSEEvent | None] = asyncio.Queue(maxsize=self.queue_size)
        self._clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[SSEEvent | None]) -> None:
        self._clients.discard(q)

    def publish(self, event: str, data: dict[str, Any]) -> int:
        """Synchronously publish an event to all subscribers from the event loop."""
        self._next_id += 1
        evt = SSEEvent(id=self._next_id, event=event, data=data)
        to_remove: list[asyncio.Queue[SSEEvent | None]] = []

        for q in list(self._clients):
            if q.full():
                dropped = self._drop_oldest_progress(q)
                if not dropped:
                    self._drain_and_close(q)
                    to_remove.append(q)
                    continue
            try:
                q.put_nowait(evt)
            except asyncio.QueueFull:
                self._drain_and_close(q)
                to_remove.append(q)

        for q in to_remove:
            self._clients.discard(q)
        return self._next_id

    def close_all(self) -> None:
        """Signal all connected SSE clients to close cleanly."""
        for q in list(self._clients):
            self._drain_and_close(q)
        self._clients.clear()

    @staticmethod
    def _drop_oldest_progress(q: asyncio.Queue[SSEEvent | None]) -> bool:
        backing: deque[SSEEvent | None] = q._queue  # type: ignore[attr-defined]
        for idx, item in enumerate(backing):
            if item is not None and item.event == "progress":
                del backing[idx]
                return True
        return False

    @staticmethod
    def _drain_and_close(q: asyncio.Queue[SSEEvent | None]) -> None:
        backing: deque[SSEEvent | None] = q._queue  # type: ignore[attr-defined]
        backing.clear()
        with contextlib.suppress(asyncio.QueueFull):
            q.put_nowait(None)


class ProgressReporter:
    """Throttles progress SSE emissions and computes 5s sliding-window speed."""

    def __init__(
        self,
        job_id: int,
        bus: EventBus,
        *,
        interval_sec: float = 1.0,
        db_flush_sec: float = 5.0,
        on_db_flush: Callable[[float, int | None, int | None], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.job_id = job_id
        self.bus = bus
        self.interval_sec = interval_sec
        self.db_flush_sec = db_flush_sec
        self.on_db_flush = on_db_flush
        self._clock = clock
        self._samples: deque[tuple[float, int]] = deque()
        self._last_sse_ts: float = -1e9
        self._last_db_ts: float = -1e9
        self._last_percent: float = -1.0
        self._last_phase: str | None = None

    def update(
        self,
        phase: str,
        bytes_done: int,
        bytes_total: int | None,
    ) -> bool:
        """Record progress sample, emit throttled SSE and DB flush callbacks."""
        now = self._clock()
        if phase != self._last_phase:
            self._samples.clear()

        self._samples.append((now, max(0, int(bytes_done))))
        cutoff = now - 5.0
        while len(self._samples) > 1 and self._samples[0][0] < cutoff:
            self._samples.popleft()

        speed_bps = self._compute_speed()
        if bytes_total and bytes_total > 0:
            percent = max(0.0, min(100.0, (bytes_done / bytes_total) * 100.0))
        else:
            percent = 0.0

        eta_sec: int | None = None
        if speed_bps and speed_bps > 0 and bytes_total and bytes_total > bytes_done:
            eta_sec = int((bytes_total - bytes_done) / speed_bps)

        if self.on_db_flush is not None and (
            now - self._last_db_ts >= self.db_flush_sec or phase != self._last_phase
        ):
            self._last_db_ts = now
            self.on_db_flush(round(percent, 1), speed_bps, eta_sec)

        phase_changed = phase != self._last_phase
        time_ok = (now - self._last_sse_ts) >= self.interval_sec
        pct_ok = abs(percent - self._last_percent) >= 0.1 or percent >= 100.0

        if not (phase_changed or (time_ok and pct_ok)):
            return False

        self._last_sse_ts = now
        self._last_percent = percent
        self._last_phase = phase
        self.bus.publish(
            "progress",
            {
                "job_id": self.job_id,
                "phase": phase,
                "percent": round(percent, 1),
                "bytes_done": int(bytes_done),
                "bytes_total": int(bytes_total) if bytes_total is not None else None,
                "speed_bps": speed_bps,
                "eta_sec": eta_sec,
                "ts": utcnow_iso(),
            },
        )
        return True

    def _compute_speed(self) -> int | None:
        if len(self._samples) < 2:
            return None
        t0, b0 = self._samples[0]
        t1, b1 = self._samples[-1]
        dt = t1 - t0
        if dt <= 0.05:
            return None
        delta_b = max(0, b1 - b0)
        return int(delta_b / dt)
