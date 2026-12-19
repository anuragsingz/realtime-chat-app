from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings
from app.database import get_engine
from app.middleware.rate_limit import RateLimitMiddleware, SecurityHeadersMiddleware
from app.routers import auth, conversations, messages, uploads, users
from app.services.redis_service import (
    check_redis_health,
    close_async_redis,
    close_sync_redis,
)
from app.utils.exceptions import (
    AppError,
    app_error_handler,
    http_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from app.utils.logging import configure_logging
from app.websocket.endpoint import router as ws_router
from app.websocket.manager import ws_manager


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.upload_path  # ensure upload directory exists
    await ws_manager.start_pubsub()
    yield
    await ws_manager.stop_pubsub()
    await close_async_redis()
    close_sync_redis()
    get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Real-Time Chat API with FastAPI WebSockets, PostgreSQL, Redis Pub/Sub, and JWT rotation.",
        lifespan=lifespan,
    )

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(HTTPException, http_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = settings.api_v1_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(users.router, prefix=prefix)
    app.include_router(conversations.router, prefix=prefix)
    app.include_router(messages.router, prefix=prefix)
    app.include_router(uploads.router, prefix=prefix)
    app.include_router(ws_router)

    @app.get("/health", tags=["System"])
    def health() -> dict[str, str]:
        return {
            "status": "healthy",
            "service": settings.app_name,
            "version": settings.app_version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @app.get("/ready", tags=["System"])
    def ready(response: Response) -> dict:
        checks: dict[str, str] = {}
        ok = True
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error:{exc.__class__.__name__}"
            ok = False

        redis_ok, redis_msg = check_redis_health()
        checks["redis"] = redis_msg
        if not ok:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            overall = "not_ready"
        elif not redis_ok:
            overall = "degraded"
        else:
            overall = "ready"
        return {"status": overall, "checks": checks, "timestamp": datetime.now(timezone.utc).isoformat()}

    return app


app = create_app()
