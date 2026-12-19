from __future__ import annotations

import threading
import time
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.services.redis_service import get_sync_redis


def get_client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        xff = request.headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class _MemoryLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, tuple[int, int]] = {}

    def hit(self, key: str, limit: int, window_s: int) -> tuple[bool, int, int]:
        now = int(time.time())
        reset = (now // window_s + 1) * window_s
        with self._lock:
            if len(self._hits) > 10000:
                self._hits = {k: v for k, v in self._hits.items() if v[1] > now}
            count, exp = self._hits.get(key, (0, reset))
            if exp <= now:
                count, exp = 0, reset
            count += 1
            self._hits[key] = (count, exp)
            return count <= limit, max(0, limit - count), exp


_mem = _MemoryLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    EXEMPT = frozenset({"/health", "/ready", "/docs", "/redoc", "/openapi.json"})

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        settings = get_settings()
        path = request.url.path
        if (
            not settings.rate_limit_enabled
            or request.method == "OPTIONS"
            or path in self.EXEMPT
            or path.startswith("/ws")
        ):
            return await call_next(request)

        ip = get_client_ip(request)
        prefix = settings.api_v1_prefix
        if path.startswith(f"{prefix}/auth/login") or path.startswith(f"{prefix}/auth/register"):
            tier, limit = "auth", settings.rate_limit_auth_per_minute
        elif path.startswith(f"{prefix}/uploads"):
            tier, limit = "upload", settings.rate_limit_upload_per_minute
        else:
            tier, limit = "api", settings.rate_limit_api_per_minute

        now = int(time.time())
        win = now // 60
        reset = (win + 1) * 60
        key = f"chat:rl:{tier}:{ip}:{win}"

        allowed, remaining = True, limit
        r = get_sync_redis()
        if r is not None:
            try:
                pipe = r.pipeline()
                pipe.incr(key)
                pipe.expire(key, 65)
                cnt, _ = pipe.execute()
                allowed = int(cnt) <= limit
                remaining = max(0, limit - int(cnt))
            except Exception:
                allowed, remaining, reset = _mem.hit(key, limit, 60)
        else:
            allowed, remaining, reset = _mem.hit(key, limit, 60)

        headers = {
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Reset": str(reset),
        }
        if not allowed:
            headers["Retry-After"] = str(max(1, reset - now))
            return JSONResponse(
                status_code=429,
                content={
                    "error": {"code": "RATE_LIMITED", "message": "Too many requests. Please slow down."},
                    "detail": "Too many requests. Please slow down.",
                },
                headers=headers,
            )

        resp = await call_next(request)
        for k, v in headers.items():
            resp.headers[k] = v
        return resp


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if get_settings().environment in ("production", "staging"):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return resp
