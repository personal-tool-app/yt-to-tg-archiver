"""Unit tests for EventBus, SSE formatting, and ProgressReporter throttling."""

from __future__ import annotations

import pytest

from app.errors import AppError
from app.events import EventBus, ProgressReporter, format_sse


def test_format_sse() -> None:
    frame = format_sse("progress", {"job_id": 1, "percent": 50.0}, 42)
    assert frame == 'id: 42\nevent: progress\ndata: {"job_id":1,"percent":50.0}\n\n'


def test_event_bus_max_clients_and_unsubscribe() -> None:
    bus = EventBus(max_clients=2, queue_size=5)
    q1 = bus.subscribe()
    q2 = bus.subscribe()
    assert bus.client_count == 2

    with pytest.raises(AppError) as exc_info:
        bus.subscribe()
    assert exc_info.value.code == "SSE_LIMIT"
    assert exc_info.value.http_status == 503

    bus.unsubscribe(q1)
    assert bus.client_count == 1
    q3 = bus.subscribe()
    assert bus.client_count == 2
    bus.unsubscribe(q2)
    bus.unsubscribe(q3)


def test_event_bus_drops_oldest_progress_and_disconnects_slow_non_progress() -> None:
    bus = EventBus(max_clients=5, queue_size=2)
    q = bus.subscribe()
    bus.publish("progress", {"percent": 10})
    bus.publish("job_update", {"status": "downloading"})
    # Queue is full [progress(10), job_update]; publishing another should drop progress(10)
    bus.publish("stats", {"total": 1})
    items = [q.get_nowait(), q.get_nowait()]
    assert [i.event for i in items if i is not None] == ["job_update", "stats"]

    # Fill with non-progress events -> slow client gets disconnected with sentinel None
    bus.publish("job_update", {"a": 1})
    bus.publish("stats", {"a": 2})
    bus.publish("worker", {"state": "busy"})
    assert bus.client_count == 0
    assert q.get_nowait() is None


def test_progress_reporter_throttling_and_speed() -> None:
    now = 100.0
    bus = EventBus(max_clients=5, queue_size=50)
    q = bus.subscribe()
    flushes: list[tuple[float, int | None, int | None]] = []

    reporter = ProgressReporter(
        job_id=7,
        bus=bus,
        interval_sec=1.0,
        db_flush_sec=5.0,
        on_db_flush=lambda pct, spd, eta: flushes.append((pct, spd, eta)),
        clock=lambda: now,
    )

    assert reporter.update("downloading", 0, 1000) is True
    assert len(flushes) == 1

    # 0.2s later -> throttled
    now = 100.2
    assert reporter.update("downloading", 200, 1000) is False

    # 1.1s later -> emitted with speed
    now = 101.1
    assert reporter.update("downloading", 500, 1000) is True
    assert len(flushes) == 1  # DB flush interval 5s not reached yet

    # 5.5s later -> emitted and DB flushed
    now = 105.5
    assert reporter.update("downloading", 900, 1000) is True
    assert len(flushes) == 2

    events = []
    while not q.empty():
        events.append(q.get_nowait())
    assert len(events) == 3
    assert events[-1] is not None
    assert events[-1].data["percent"] == 90.0
    assert events[-1].data["speed_bps"] is not None
    assert events[-1].data["eta_sec"] is not None


async def test_event_bus_close_all_wakes_awaiting_consumer() -> None:
    import asyncio

    bus = EventBus(max_clients=2, queue_size=5)
    q = bus.subscribe()

    async def _consumer() -> object:
        return await q.get()

    task = asyncio.create_task(_consumer())
    await asyncio.sleep(0)  # ensure consumer is awaiting q.get()
    bus.close_all()
    result = await asyncio.wait_for(task, timeout=1.0)
    assert result is None
