"""Integration tests for REST API endpoints (AC-01..AC-11, AC-16, AC-17)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.auth import hash_password
from app.config import Settings
from app.main import create_app


def _make_app(tmp_path: Path, **overrides: Any) -> Any:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "upload_backend": "dummy",
        "cookie_secure": False,
        "session_secret": "test-session-secret-0123456789abcdef",
        "admin_username": "admin",
        "admin_password_hash": hash_password("secret123"),
        "data_dir": tmp_path / "data",
        "tmp_dir": tmp_path / "tmp",
        "min_free_disk_mb": 1,
        "disk_hard_stop_mb": 0,
        "job_cooldown_min_sec": 0,
        "job_cooldown_max_sec": 0,
        "_env_file": None,
    }
    defaults.update(overrides)
    return create_app(Settings(**defaults), start_worker=False)


async def _login(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/login",
        data={"username": "admin", "password": "secret123"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"] == "/"


async def test_auth_required_and_login_logout(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        assert (await client.get("/healthz")).status_code == 200
        unauth = await client.get("/api/jobs")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "UNAUTHORIZED"

        bad = await client.post("/login", data={"username": "admin", "password": "wrong"})
        assert bad.status_code == 401

        await _login(client)
        ok = await client.get("/api/jobs")
        assert ok.status_code == 200

        out = await client.post("/logout", follow_redirects=False)
        assert out.status_code == 303
        assert out.headers["location"] == "/login"
        assert (await client.get("/api/jobs")).status_code == 401


async def test_enqueue_dedup_sources_list_retry_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_resolve(
        source_id: int,
        url: str,
        kind: str,
        tabs: Any,
        settings: Any,
        repo: Any,
        bus: Any,
        **kw: Any,
    ) -> None:
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "chanvid0001",
                    "url": "https://www.youtube.com/watch?v=chanvid0001",
                    "title": "From Channel",
                }
            ],
            source_id=source_id,
        )
        await repo.update_source(
            source_id, status="ready", title="Test Channel", total_found=1, added=1
        )

    monkeypatch.setattr("app.routers.jobs.resolve_source", fake_resolve)

    app = _make_app(tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        await _login(client)

        # AC-05 / NO_VALID_URL
        r_bad = await client.post(
            "/api/jobs/enqueue", json={"input": "not a url\nhttp://evil.com/x"}
        )
        assert r_bad.status_code == 422
        assert r_bad.json()["error"]["code"] == "NO_VALID_URL"

        # > 1MB body -> 413
        r_big = await client.post("/api/jobs/enqueue", content=b"x" * (1024 * 1024 + 5))
        assert r_big.status_code == 413

        # AC-01, AC-02, AC-03, AC-05
        r_enq = await client.post(
            "/api/jobs/enqueue",
            json={
                "input": (
                    "https://youtu.be/dQw4w9WgXcQ?t=10\n"
                    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLxyz\n"
                    "https://www.youtube.com/shorts/AbCdEfGhI_1\n"
                    "https://www.youtube.com/@mychannel\n"
                    "linh tinh"
                )
            },
        )
        assert r_enq.status_code == 202
        body = r_enq.json()
        assert body["videos"]["added"] == 2
        assert body["videos"]["invalid"] == 1
        assert body["invalid_lines"] == ["linh tinh"]
        assert len(body["sources"]) == 1
        src_id = body["sources"][0]["id"]

        await asyncio.sleep(0.05)
        r_src = await client.get(f"/api/sources/{src_id}")
        assert r_src.status_code == 200
        assert r_src.json()["status"] == "ready"
        assert r_src.json()["added"] == 1

        # AC-04 duplicate
        r_dup = await client.post(
            "/api/jobs/enqueue",
            json={"input": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )
        assert r_dup.status_code == 202
        assert r_dup.json()["videos"]["duplicates"] == 1
        assert r_dup.json()["videos"]["existing"][0]["youtube_video_id"] == "dQw4w9WgXcQ"

        # AC-06 list & search
        r_list = await client.get("/api/jobs?q=From%20Channel&limit=10&offset=0&sort=queue")
        assert r_list.status_code == 200
        assert r_list.json()["total"] == 1

        # Stats
        r_stats = await client.get("/api/stats")
        assert r_stats.status_code == 200
        assert r_stats.json()["total"] == 3
        assert r_stats.json()["pending"] == 3

        # Job detail + logs (AC-11)
        job_id = r_list.json()["items"][0]["id"]
        await app.state.repo.add_log(job_id, "info", "first log")
        r_det = await client.get(f"/api/jobs/{job_id}")
        assert r_det.status_code == 200
        assert r_det.json()["logs"][0]["message"] == "first log"

        # Cancel non-active -> 409 INVALID_TRANSITION; missing -> 404
        assert (await client.post(f"/api/jobs/{job_id}/cancel")).status_code == 409
        assert (await client.post("/api/jobs/99999/cancel")).status_code == 404

        # Mark failed then retry single & retry-failed (AC-09)
        claimed = await app.state.repo.claim_next_job()
        assert claimed is not None
        # Active job cannot be deleted -> 409 JOB_ACTIVE
        del_act = await client.delete(f"/api/jobs/{claimed['id']}")
        assert del_act.status_code == 409
        assert del_act.json()["error"]["code"] == "JOB_ACTIVE"

        from app.errors import AppError

        await app.state.repo.mark_failed(
            claimed["id"], AppError.from_catalog("VIDEO_UNAVAILABLE", "gone")
        )
        assert (await client.post(f"/api/jobs/{claimed['id']}/retry")).status_code == 200
        await app.state.repo.claim_next_job()
        await app.state.repo.mark_failed(
            claimed["id"], AppError.from_catalog("VIDEO_UNAVAILABLE", "gone")
        )
        r_rall = await client.post("/api/jobs/retry-failed")
        assert r_rall.status_code == 200 and r_rall.json()["retried"] == 1

        # Delete single & bulk
        assert (await client.delete(f"/api/jobs/{claimed['id']}")).status_code == 204
        r_bulk = await client.delete("/api/jobs?status=pending")
        assert r_bulk.status_code == 200 and r_bulk.json()["deleted"] == 2


async def test_worker_system_and_cookies_settings(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        await _login(client)

        r_sys = await client.get("/api/system")
        assert r_sys.status_code == 200
        sys_data = r_sys.json()
        assert "disk_free_bytes" in sys_data
        assert "ytdlp_version" in sys_data
        assert sys_data["upload_backend"] == "dummy"

        r_w = await client.get("/api/worker")
        assert r_w.status_code == 200
        r_p = await client.post("/api/worker/pause")
        assert r_p.status_code == 200 and r_p.json()["paused"] is True
        assert r_p.json()["pause_reason"] == "USER"
        r_res = await client.post("/api/worker/resume")
        assert r_res.status_code == 200 and r_res.json()["paused"] is False

        # LOW_DISK resume -> 409
        app.state.manager._disk_free_fn = lambda _: 100
        r_low = await client.post("/api/worker/resume")
        assert r_low.status_code == 409
        assert r_low.json()["error"]["code"] == "LOW_DISK"

        # Cookies invalid -> 422
        r_bad_ck = await client.put(
            "/api/settings/cookies",
            files={"file": ("cookies.txt", b"invalid stuff", "text/plain")},
        )
        assert r_bad_ck.status_code == 422
        assert r_bad_ck.json()["error"]["code"] == "COOKIES_INVALID"

        # Cookies valid -> 200, never leaks raw cookie value
        secret_sid = "TOP_SECRET_COOKIE_SID_VALUE_XYZ"
        valid_ck = (
            "# Netscape HTTP Cookie File\n"
            f".youtube.com\tTRUE\t/\tTRUE\t1893456000\tSID\t{secret_sid}\n"
        ).encode()
        r_ok_ck = await client.put(
            "/api/settings/cookies",
            files={"file": ("cookies.txt", valid_ck, "text/plain")},
        )
        assert r_ok_ck.status_code == 200
        assert r_ok_ck.json()["exists"] is True
        assert r_ok_ck.json()["youtube_cookie_count"] == 1
        assert secret_sid not in r_ok_ck.text

        r_get_ck = await client.get("/api/settings/cookies")
        assert r_get_ck.status_code == 200
        assert secret_sid not in r_get_ck.text

        assert (await client.delete("/api/settings/cookies")).status_code == 204
        assert (await client.get("/api/settings/cookies")).json()["exists"] is False

        # Empty status query param from HTMX #jobs-query-state ("Tất cả") must return 200
        ui_all = await client.get("/ui/jobs?status=&offset=0&q=")
        assert ui_all.status_code == 200
