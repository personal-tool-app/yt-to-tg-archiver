"""FastAPI application factory, security middleware, lifespan, and router wiring."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.auth import AuthRedirectError, LoginRateLimiter
from app.config import Settings, get_settings
from app.db import checkpoint_wal, connect, init_db, quick_check
from app.errors import AppError, app_error_handler, validation_error_handler
from app.events import EventBus
from app.repo import Repo
from app.routers.auth import router as auth_router
from app.routers.events import router as events_router
from app.routers.events import system_sampler_loop
from app.routers.jobs import router as jobs_router
from app.routers.pages import router as pages_router
from app.routers.settings import router as settings_router
from app.routers.system import router as system_router
from app.routers.worker import router as worker_router
from app.system import check_cryptg, check_ffmpeg, check_js_runtime
from app.worker.cleanup import wipe_tmp
from app.worker.manager import WorkerManager
from app.worker.pipeline import Pipeline
from app.worker.uploader import get_uploader

logger = logging.getLogger(__name__)
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_TRUSTED_PROXY_IPS = frozenset({"127.0.0.1", "::1"})


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


async def _auth_redirect_handler(_request: Request, _exc: AuthRedirectError) -> RedirectResponse:
    return RedirectResponse("/login", status_code=303)


def _expected_request_host(request: Request) -> str:
    peer = request.client.host if request.client else ""
    if peer in _TRUSTED_PROXY_IPS:
        xfh = request.headers.get("x-forwarded-host", "").split(",")[0].strip().lower()
        if xfh:
            return xfh
    return request.headers.get("host", "").strip().lower()


def create_app(
    settings: Settings | None = None,
    *,
    start_worker: bool = True,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()
    _configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(cfg.data_dir, 0o700)
        cfg.tmp_dir.mkdir(parents=True, exist_ok=True)

        conn = await connect(cfg.db_file)
        await init_db(conn)
        ok, detail = await quick_check(conn)
        if not ok:
            logger.critical("SQLite quick_check failed: %s", detail)
            await conn.close()
            raise RuntimeError(f"SQLite quick_check failed: {detail}")

        repo = Repo(
            conn,
            max_attempts_default=cfg.job_max_attempts,
            backoff_base_sec=cfg.retry_backoff_base_sec,
            backoff_max_sec=cfg.retry_backoff_max_sec,
        )
        bus = EventBus(max_clients=cfg.sse_max_clients)
        wiped = wipe_tmp(cfg.tmp_dir)
        recovered = await repo.recover_jobs()
        pruned_logs = await repo.prune_logs(30)

        uploader = get_uploader(cfg, repo=repo, bus=bus)
        if start_worker or cfg.upload_backend == "dummy":
            try:
                await uploader.connect()
            except AppError as exc:
                if exc.code == "TELEGRAM_AUTH":
                    logger.error(
                        "Telegram auth failed on startup (%s); pausing worker with TELEGRAM_AUTH",
                        exc.message,
                    )
                    await repo.set_paused(True, "TELEGRAM_AUTH")
                else:
                    raise

        if not check_cryptg():
            logger.warning("cryptg is not installed; Telethon encryption will use pure Python")
        if not check_ffmpeg():
            logger.warning("ffmpeg/ffprobe not found in PATH")
        js_info = await check_js_runtime(cfg.js_runtime, cfg.js_runtime_path)
        if not js_info["available"]:
            logger.warning("JS runtime '%s' is not available in PATH", cfg.js_runtime)

        pipeline = Pipeline(cfg, repo, bus, uploader)
        manager = WorkerManager(cfg, repo, bus, pipeline)
        bg_tasks: set[asyncio.Task[Any]] = set()

        app.state.settings = cfg
        app.state.db = conn
        app.state.repo = repo
        app.state.bus = bus
        app.state.uploader = uploader
        app.state.pipeline = pipeline
        app.state.manager = manager
        app.state.bg_tasks = bg_tasks
        app.state.login_limiter = LoginRateLimiter()
        app.state.login_fail_delay_sec = 0.3
        app.state.started_monotonic = time.monotonic()

        sampler_task = asyncio.create_task(system_sampler_loop(app, 5.0), name="system-sampler")
        if start_worker:
            await manager.start()

        logger.info(
            "Startup complete (wiped=%d tmp entries, recovered=%d jobs, pruned_logs=%d)",
            wiped,
            recovered,
            pruned_logs,
        )

        try:
            yield
        finally:
            if start_worker:
                await manager.stop()
            for t in list(bg_tasks):
                t.cancel()
            if bg_tasks:
                await asyncio.gather(*bg_tasks, return_exceptions=True)
            sampler_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sampler_task
            bus.close_all()
            await uploader.disconnect()
            await checkpoint_wal(conn)
            await conn.close()

    app = FastAPI(
        title="YT-to-TG Archiver",
        lifespan=lifespan,
        docs_url=None if cfg.app_env == "production" else "/docs",
        openapi_url=None if cfg.app_env == "production" else "/openapi.json",
        redoc_url=None,
    )

    @app.middleware("http")
    async def security_and_csrf_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method in _MUTATING_METHODS:
            origin = request.headers.get("origin")
            if origin is not None:
                origin_host = urlparse(origin).netloc.lower()
                expected = _expected_request_host(request)
                if not origin_host or not expected or origin_host != expected:
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "CSRF_ORIGIN_MISMATCH",
                                "message": "Nguồn yêu cầu không hợp lệ.",
                            }
                        },
                    )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        path = request.url.path
        if (
            path.startswith("/api/") or path == "/" or path.startswith("/ui/")
        ) and path != "/api/events":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.add_middleware(
        SessionMiddleware,
        secret_key=cfg.session_secret or "dev-test-only-session-secret-key",
        session_cookie="archiver_session",
        max_age=cfg.session_max_age_hours * 3600,
        same_site="strict",
        https_only=cfg.cookie_secure,
    )
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(AuthRedirectError, _auth_redirect_handler)  # type: ignore[arg-type]

    static_dir = Path(__file__).resolve().parent / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    app.include_router(system_router)
    app.include_router(auth_router)
    app.include_router(pages_router)
    app.include_router(jobs_router)
    app.include_router(worker_router)
    app.include_router(settings_router)
    app.include_router(events_router)

    return app


app = create_app()
