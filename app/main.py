"""FastAPI application factory and lifespan management."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.config import Settings, get_settings
from app.db import checkpoint_wal, connect, init_db, quick_check
from app.errors import AppError, app_error_handler, validation_error_handler
from app.events import EventBus
from app.repo import Repo
from app.worker.cleanup import wipe_tmp
from app.worker.manager import WorkerManager
from app.worker.pipeline import Pipeline
from app.worker.uploader import get_uploader

logger = logging.getLogger(__name__)


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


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

        pipeline = Pipeline(cfg, repo, bus, uploader)
        manager = WorkerManager(cfg, repo, bus, pipeline)

        app.state.settings = cfg
        app.state.db = conn
        app.state.repo = repo
        app.state.bus = bus
        app.state.uploader = uploader
        app.state.pipeline = pipeline
        app.state.manager = manager
        app.state.started_monotonic = time.monotonic()

        if start_worker:
            await manager.start()

        logger.info(
            "Startup complete (wiped=%d tmp entries, recovered=%d jobs, start_worker=%s)",
            wiped,
            recovered,
            start_worker,
        )

        try:
            yield
        finally:
            if start_worker:
                await manager.stop()
            bus.close_all()
            await uploader.disconnect()
            await checkpoint_wal(conn)
            await conn.close()

    app = FastAPI(
        title="YT-to-TG Archiver",
        lifespan=lifespan,
        docs_url=None if cfg.app_env == "production" else "/docs",
        redoc_url=None,
    )
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
