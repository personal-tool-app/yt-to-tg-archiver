"""Integration tests for HTML pages, HTMX partials, XSS escaping, and friendly errors."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from app.auth import hash_password
from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.ui_copy import ERROR_COPY


def _ui_app(tmp_path: Path) -> Any:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        cookie_secure=False,
        session_secret="ui-test-secret-0123456789abcdef01",
        admin_username="admin",
        admin_password_hash=hash_password("secret123"),
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        min_free_disk_mb=1,
        disk_hard_stop_mb=0,
        _env_file=None,
    )
    return create_app(cfg, start_worker=False)


async def test_pages_auth_dom_ids_xss_and_friendly_errors(tmp_path: Path) -> None:
    app = _ui_app(tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        # Unauthenticated dashboard redirects 303 -> /login
        r_unauth = await client.get("/", follow_redirects=False)
        assert r_unauth.status_code == 303
        assert r_unauth.headers["location"] == "/login"

        # Login page renders Vietnamese form
        r_login = await client.get("/login")
        assert r_login.status_code == 200
        assert "Đăng nhập" in r_login.text

        # Authenticate
        r_post = await client.post(
            "/login",
            data={"username": "admin", "password": "secret123"},
            follow_redirects=False,
        )
        assert r_post.status_code == 303

        # Dashboard renders required DOM IDs and embedded ui-copy JSON
        r_home = await client.get("/")
        assert r_home.status_code == 200
        for dom_id in (
            'id="stats"',
            'id="jobs-table"',
            'id="active-job"',
            'id="toasts"',
            'id="modal"',
            'id="drawer"',
            'id="ui-copy"',
        ):
            assert dom_id in r_home.text
        assert "Kho lưu video" in r_home.text

        # Static app.js served
        r_js = await client.get("/static/app.js")
        assert r_js.status_code == 200
        assert "EventSource" in r_js.text

        # Seed a failed job with XSS payload in title
        repo = app.state.repo
        xss_title = '<script>alert("xss")</script>'
        await repo.enqueue_videos(
            [
                {
                    "youtube_video_id": "xss12345678",
                    "url": "https://www.youtube.com/watch?v=xss12345678",
                    "title": xss_title,
                },
                {
                    "youtube_video_id": "ok_12345678",
                    "url": "https://www.youtube.com/watch?v=ok_12345678",
                    "title": "Clean Video",
                },
            ]
        )
        claimed = await repo.claim_next_job()
        assert claimed is not None
        await repo.mark_failed(
            claimed["id"],
            AppError.from_catalog("BOT_DETECTED", "Sign in to confirm you're not a bot"),
        )

        # /ui/jobs filtering + XSS escape
        r_failed = await client.get("/ui/jobs?status=failed")
        assert r_failed.status_code == 200
        assert xss_title not in r_failed.text
        assert "&lt;script&gt;alert(&#34;xss&#34;)&lt;/script&gt;" in r_failed.text
        assert "Clean Video" not in r_failed.text
        assert ERROR_COPY["BOT_DETECTED"]["title"] in r_failed.text

        # /ui/stats
        r_stats = await client.get("/ui/stats?status=failed")
        assert r_stats.status_code == 200
        assert "Thử lại tất cả video lỗi" in r_stats.text

        # /ui/jobs/{id} shows friendly error block outside <details> and raw code inside <details>
        r_det = await client.get(f"/ui/jobs/{claimed['id']}")
        assert r_det.status_code == 200
        assert ERROR_COPY["BOT_DETECTED"]["title"] in r_det.text
        assert ERROR_COPY["BOT_DETECTED"]["hint"] in r_det.text
        before_details = r_det.text.split("<details", 1)[0]
        assert "BOT_DETECTED" not in before_details
        assert "BOT_DETECTED" in r_det.text
