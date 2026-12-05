"""System telemetry and public Docker healthcheck endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.auth import require_auth
from app.schemas import SystemOut
from app.system import get_system_snapshot

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/api/system", response_model=SystemOut, dependencies=[Depends(require_auth)])
async def get_system(request: Request) -> SystemOut:
    settings = request.app.state.settings
    uploader = request.app.state.uploader
    started = request.app.state.started_monotonic
    snap = await get_system_snapshot(
        settings,
        telegram_connected=uploader.is_connected(),
        started_monotonic=started,
    )
    return SystemOut(**snap)
