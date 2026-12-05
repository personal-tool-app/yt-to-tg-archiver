"""Worker control API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.auth import require_auth
from app.schemas import WorkerOut

router = APIRouter(prefix="/api/worker", dependencies=[Depends(require_auth)])


@router.get("", response_model=WorkerOut)
async def get_worker_status(request: Request) -> WorkerOut:
    manager = request.app.state.manager
    return WorkerOut(**(await manager.snapshot()))


@router.post("/pause", response_model=WorkerOut)
async def pause_worker(request: Request) -> WorkerOut:
    manager = request.app.state.manager
    return WorkerOut(**(await manager.pause("USER")))


@router.post("/resume", response_model=WorkerOut)
async def resume_worker(request: Request) -> WorkerOut:
    manager = request.app.state.manager
    return WorkerOut(**(await manager.resume()))
