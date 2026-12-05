"""Integration tests for SSE /api/events streaming, hello, heartbeat, and 5-client cap."""

from __future__ import annotations

import asyncio
import json
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn

from app.auth import hash_password
from app.config import Settings
from app.main import create_app


def _sse_app(tmp_path: Path, **overrides: object) -> object:
    defaults = {
        "app_env": "test",
        "upload_backend": "dummy",
        "cookie_secure": False,
        "session_secret": "sse-test-secret-0123456789abcdef01",
        "admin_username": "admin",
        "admin_password_hash": hash_password("secret123"),
        "data_dir": tmp_path / "data",
        "tmp_dir": tmp_path / "tmp",
        "sse_max_clients": 5,
        "_env_file": None,
    }
    defaults.update(overrides)
    return create_app(Settings(**defaults), start_worker=False)  # type: ignore[arg-type]


@asynccontextmanager
async def _run_uvicorn(app: object) -> AsyncIterator[str]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    sock.setblocking(False)
    port = sock.getsockname()[1]

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(50):
            if server.started:
                break
            await asyncio.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=5.0)
        sock.close()


async def test_sse_hello_live_event_and_heartbeat(tmp_path: Path) -> None:
    app = _sse_app(tmp_path)
    async with _run_uvicorn(app) as base_url, httpx.AsyncClient(base_url=base_url) as client:
        app.state.sse_heartbeat_sec = 0.08  # type: ignore[attr-defined]
        r = await client.post(
            "/login",
            data={"username": "admin", "password": "secret123"},
            follow_redirects=False,
        )
        assert r.status_code == 303

        async with client.stream("GET", "/api/events") as resp:
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers["content-type"]
            it = resp.aiter_lines()

            got_hello = False
            for _ in range(10):
                ln = await asyncio.wait_for(it.__anext__(), timeout=2.0)
                if ln.startswith("data:") and '"worker"' in ln:
                    payload = json.loads(ln[len("data:") :].strip())
                    assert "stats" in payload and "system" in payload
                    got_hello = True
                    break
            assert got_hello

            got_ping = False
            for _ in range(8):
                ln = await asyncio.wait_for(it.__anext__(), timeout=2.0)
                if ln == ": ping":
                    got_ping = True
                    break
            assert got_ping

            app.state.bus.publish(  # type: ignore[attr-defined]
                "progress",
                {"job_id": 1, "phase": "downloading", "percent": 42.5},
            )
            got_prog = False
            for _ in range(8):
                ln = await asyncio.wait_for(it.__anext__(), timeout=2.0)
                if "42.5" in ln:
                    got_prog = True
                    break
            assert got_prog


async def test_sse_limit_5_clients_6th_gets_503_and_disconnect_frees_slot(
    tmp_path: Path,
) -> None:
    app = _sse_app(tmp_path, sse_max_clients=5)
    async with _run_uvicorn(app) as base_url, httpx.AsyncClient(base_url=base_url) as client:
        await client.post(
            "/login",
            data={"username": "admin", "password": "secret123"},
            follow_redirects=False,
        )
        bus = app.state.bus  # type: ignore[attr-defined]
        held = [bus.subscribe() for _ in range(5)]
        assert bus.client_count == 5

        r_503 = await client.get("/api/events")
        assert r_503.status_code == 503
        assert r_503.json()["error"]["code"] == "SSE_LIMIT"

        bus.unsubscribe(held.pop())
        assert bus.client_count == 4
        async with client.stream("GET", "/api/events") as resp:
            assert resp.status_code == 200
            line = await asyncio.wait_for(resp.aiter_lines().__anext__(), timeout=2.0)
            assert line == "retry: 3000"

        for q in held:
            bus.unsubscribe(q)
