"""Authentication helpers: scrypt hashing, session dependency, and login rate limiter."""

from __future__ import annotations

import base64
import hashlib
import hmac
import math
import secrets
import time
from collections.abc import Callable

from fastapi import Request

from app.errors import AppError

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
_TRUSTED_PROXY_IPS = frozenset({"127.0.0.1", "::1"})


class AuthRedirectError(Exception):
    """Raised by require_auth on HTML routes to redirect unauthenticated browsers to /login."""


class LoginRateLimiter:
    """In-memory sliding-window login failure limiter (5 failures / 15 min / IP)."""

    def __init__(
        self,
        *,
        max_failures: int = 5,
        window_sec: float = 900.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window_sec = window_sec
        self._clock = clock
        self._attempts: dict[str, list[float]] = {}

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_sec
        for ip in list(self._attempts.keys()):
            kept = [ts for ts in self._attempts[ip] if ts > cutoff]
            if kept:
                self._attempts[ip] = kept
            else:
                del self._attempts[ip]

    def check_locked(self, ip: str) -> int | None:
        """Return Retry-After seconds if IP is currently locked, else None."""
        now = self._clock()
        self._prune(now)
        timestamps = self._attempts.get(ip)
        if not timestamps or len(timestamps) < self.max_failures:
            return None
        oldest = timestamps[0]
        remaining = max(1, math.ceil((oldest + self.window_sec) - now))
        return remaining

    def record_failure(self, ip: str) -> None:
        now = self._clock()
        self._prune(now)
        self._attempts.setdefault(ip, []).append(now)

    def reset(self, ip: str) -> None:
        self._attempts.pop(ip, None)


def get_client_ip(request: Request) -> str:
    """Extract client IP, trusting X-Forwarded-For ONLY when peer is loopback."""
    peer = request.client.host if request.client else "unknown"
    if peer in _TRUSTED_PROXY_IPS:
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            first = xff.split(",")[0].strip()
            if first:
                return first
    return peer


def hash_password(password: str) -> str:
    """Hash password with scrypt in format scrypt:<N>:<r>:<p>:<salt_b64url>:<hash_b64url>."""
    if not password:
        raise ValueError("Password must not be empty")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    hash_b64 = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt:{SCRYPT_N}:{SCRYPT_R}:{SCRYPT_P}:{salt_b64}:{hash_b64}"


def verify_password(password: str, stored: str) -> bool:
    """Verify password against stored scrypt hash using constant-time comparison."""
    if not password or not stored:
        return False
    parts = stored.split(":")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
    except Exception:
        return False
    if n <= 1 or r <= 0 or p <= 0 or not salt or not expected:
        return False
    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(derived, expected)


def constant_time_equal(a: str, b: str) -> bool:
    """Compare two strings in constant time."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


async def require_auth(request: Request) -> str:
    """FastAPI dependency enforcing valid session cookie on protected routes."""
    session = getattr(request, "session", {})
    if session.get("auth") is True and session.get("user"):
        return str(session["user"])
    if request.url.path.startswith("/api/"):
        raise AppError("UNAUTHORIZED", "Bạn cần đăng nhập để tiếp tục.", http_status=401)
    raise AuthRedirectError()
