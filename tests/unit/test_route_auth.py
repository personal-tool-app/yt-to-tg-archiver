"""Verify every protected FastAPI route depends on require_auth."""

from __future__ import annotations

from pathlib import Path

from fastapi.routing import APIRoute

from app.auth import require_auth
from app.config import Settings
from app.main import create_app

PUBLIC_PATHS = frozenset({"/healthz", "/login", "/docs", "/docs/oauth2-redirect", "/openapi.json"})


def test_all_non_public_routes_require_auth(tmp_path: Path) -> None:
    cfg = Settings(
        app_env="test",
        upload_backend="dummy",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        _env_file=None,
    )
    app = create_app(cfg, start_worker=False)

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path in PUBLIC_PATHS:
            continue
        dep_calls = {dep.call for dep in route.dependant.dependencies}
        assert require_auth in dep_calls, f"Route {route.methods} {route.path} missing require_auth"
