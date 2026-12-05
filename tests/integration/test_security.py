"""Integration tests for login rate limit, CSRF origin check, security headers, and log safety."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.auth import hash_password
from app.config import Settings
from app.main import create_app


def _sec_app(tmp_path: Path) -> Any:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        cookie_secure=False,
        session_secret="super-secret-session-token-0123456789",
        admin_username="admin",
        admin_password_hash=hash_password("CorrectPassword123!"),
        tg_api_id=999999,
        tg_api_hash="SECRET_TG_API_HASH_VALUE",
        tg_bot_token="123456:SECRET_TG_BOT_TOKEN_VALUE",
        tg_channel_id=-1001234567890,
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        min_free_disk_mb=1,
        disk_hard_stop_mb=0,
        _env_file=None,
    )
    return create_app(cfg, start_worker=False)


async def test_login_rate_limit_429_and_trusted_xff(tmp_path: Path) -> None:
    app = _sec_app(tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 12345)),
            base_url="http://test",
        ) as client,
    ):
        app.state.login_fail_delay_sec = 0.0

        # 5 wrong attempts from forwarded IP 203.0.113.10 -> 401 each
        for _ in range(5):
            r = await client.post(
                "/login",
                data={"username": "admin", "password": "wrong"},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert r.status_code == 401

        # 6th attempt from same IP -> 429 RATE_LIMITED / Retry-After
        r6 = await client.post(
            "/login",
            data={"username": "admin", "password": "CorrectPassword123!"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert r6.status_code == 429
        assert int(r6.headers["Retry-After"]) >= 1
        assert "Thử lại sau" in r6.text

        # Different forwarded IP still allowed
        r_other = await client.post(
            "/login",
            data={"username": "admin", "password": "CorrectPassword123!"},
            headers={"X-Forwarded-For": "203.0.113.99"},
            follow_redirects=False,
        )
        assert r_other.status_code == 303

    # Untrusted peer (not 127.0.0.1/::1) cannot spoof X-Forwarded-For
    app2 = _sec_app(tmp_path / "p2")
    async with (
        app2.router.lifespan_context(app2),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app2, client=("10.0.0.5", 12345)),
            base_url="http://test",
        ) as client2,
    ):
        app2.state.login_fail_delay_sec = 0.0
        for i in range(5):
            r = await client2.post(
                "/login",
                data={"username": "admin", "password": "wrong"},
                headers={"X-Forwarded-For": f"198.51.100.{i}"},
            )
            assert r.status_code == 401
        r_locked = await client2.post(
            "/login",
            data={"username": "admin", "password": "wrong"},
            headers={"X-Forwarded-For": "198.51.100.99"},
        )
        assert r_locked.status_code == 429


async def test_csrf_origin_security_headers_and_no_secret_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    app = _sec_app(tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 12345)),
            base_url="http://testserver",
        ) as client,
    ):
        app.state.login_fail_delay_sec = 0.0

        # Login with matching Origin succeeds
        r_login = await client.post(
            "/login",
            data={"username": "admin", "password": "CorrectPassword123!"},
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        assert r_login.status_code == 303

        # Security headers on authenticated HTML
        r_home = await client.get("/")
        assert r_home.status_code == 200
        assert r_home.headers["X-Content-Type-Options"] == "nosniff"
        assert r_home.headers["X-Frame-Options"] == "DENY"
        assert r_home.headers["Referrer-Policy"] == "same-origin"
        assert r_home.headers["Cache-Control"] == "no-store"

        # Foreign Origin -> 403 CSRF_ORIGIN_MISMATCH
        r_csrf = await client.post(
            "/api/worker/pause",
            headers={"Origin": "https://evil.example.com"},
        )
        assert r_csrf.status_code == 403
        assert r_csrf.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"

        # Missing Origin or matching Origin -> 200
        r_no_origin = await client.post("/api/worker/pause")
        assert r_no_origin.status_code == 200
        assert r_no_origin.headers["Cache-Control"] == "no-store"

        # Upload cookies and confirm neither raw cookie value nor env secrets appear in logs
        cookie_secret = "SECRET_COOKIE_SID_NEVER_LOGGED"
        ck_bytes = (
            "# Netscape HTTP Cookie File\n"
            f".youtube.com\tTRUE\t/\tTRUE\t1893456000\tSID\t{cookie_secret}\n"
        ).encode()
        r_ck = await client.put(
            "/api/settings/cookies",
            files={"file": ("cookies.txt", ck_bytes, "text/plain")},
        )
        assert r_ck.status_code == 200

        r_sys = await client.get("/api/system")
        assert r_sys.status_code == 200

    log_blob = caplog.text
    for secret in (
        "SECRET_TG_API_HASH_VALUE",
        "SECRET_TG_BOT_TOKEN_VALUE",
        "super-secret-session-token-0123456789",
        "CorrectPassword123!",
        cookie_secret,
    ):
        assert secret not in log_blob


async def test_production_disables_openapi_and_docs(tmp_path: Path) -> None:
    cfg = Settings(
        app_env="production",
        upload_backend="dummy",
        cookie_secure=False,
        session_secret="prod-secret-session-token-0123456789",
        admin_username="admin",
        admin_password_hash=hash_password("CorrectPassword123!"),
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        min_free_disk_mb=1,
        disk_hard_stop_mb=0,
        _env_file=None,
    )
    app = create_app(cfg, start_worker=False)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        assert (await client.get("/healthz")).status_code == 200
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
