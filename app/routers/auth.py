"""Authentication routes: /login (rate-limited) and /logout."""

from __future__ import annotations

import asyncio
import math
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth import constant_time_equal, get_client_ip, require_auth, verify_password

router = APIRouter()
_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    if request.session.get("auth") is True:
        return RedirectResponse("/", status_code=303)  # type: ignore[return-value]
    return _TEMPLATES.TemplateResponse(
        request,
        "login.html",
        {"error": None, "username": ""},
    )


@router.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
) -> HTMLResponse:
    settings = request.app.state.settings
    limiter = request.app.state.login_limiter
    ip = get_client_ip(request)

    retry_after = limiter.check_locked(ip)
    if retry_after is not None:
        mins = max(1, math.ceil(retry_after / 60))
        return _TEMPLATES.TemplateResponse(
            request,
            "login.html",
            {
                "error": f"Đăng nhập sai quá nhiều lần. Thử lại sau {mins} phút.",
                "username": username,
            },
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    user_ok = constant_time_equal(username.strip(), settings.admin_username)
    pass_ok = verify_password(password, settings.admin_password_hash)

    if user_ok and pass_ok:
        limiter.reset(ip)
        request.session.clear()
        request.session["auth"] = True
        request.session["user"] = settings.admin_username
        return RedirectResponse("/", status_code=303)  # type: ignore[return-value]

    limiter.record_failure(ip)
    delay = float(getattr(request.app.state, "login_fail_delay_sec", 0.3))
    if delay > 0:
        await asyncio.sleep(delay)

    return _TEMPLATES.TemplateResponse(
        request,
        "login.html",
        {
            "error": "Tên đăng nhập hoặc mật khẩu chưa đúng.",
            "username": username,
        },
        status_code=401,
    )


@router.post("/logout")
async def logout(request: Request, _user: str = Depends(require_auth)) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
