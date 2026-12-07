"""Server-Sent Events (SSE) endpoint and periodic SystemSampler task."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import StreamingResponse

from app.auth import require_auth
from app.events import EventBus, format_sse
from app.system import get_sse_system_payload

logger = logging.getLogger(__name__)

router = APIRouter()


async def system_sampler_loop(app: FastAPI, interval_sec: float = 5.0) -> None:
    """Periodically sample disk/RAM/load and publish `system` SSE events."""
    settings = app.state.settings
    bus: EventBus = app.state.bus
    while True:
        try:
            await asyncio.sleep(interval_sec)
            if bus.client_count == 0:
                continue
            payload = await asyncio.to_thread(get_sse_system_payload, settings)
            bus.publish("system", payload)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("SystemSampler iteration failed")


@router.get("/api/events", dependencies=[Depends(require_auth)])
async def sse_events(request: Request) -> StreamingResponse:
    """Stream realtime worker/job/progress/stats/system/log events via SSE."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    bus: EventBus = request.app.state.bus
    manager = request.app.state.manager
    heartbeat_sec = float(getattr(app_state := request.app.state, "sse_heartbeat_sec", 15.0))
    del app_state

    q = bus.subscribe()

    # Build initial `hello` snapshot before streaming begins
    try:
        hello_payload: dict[str, Any] = {
            "worker": await manager.snapshot(),
            "active_job": await repo.get_active_job(),
            "next_job": await repo.get_next_pending_preview(),
            "stats": await repo.get_stats(),
            "system": await asyncio.to_thread(get_sse_system_payload, settings),
        }
    except Exception:
        bus.unsubscribe(q)
        raise

    async def event_stream() -> AsyncIterator[str]:
        try:
            yield "retry: 3000\n\n"
            yield format_sse("hello", hello_payload, 0)
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=heartbeat_sec)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                if ev is None:
                    break
                yield format_sse(ev.event, ev.data, ev.id)
        except asyncio.CancelledError:
            pass
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
