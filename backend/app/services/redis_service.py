from __future__ import annotations

import logging

import redis
import redis.asyncio as aioredis

from app.config import get_settings

logger = logging.getLogger(__name__)

_sync_redis: redis.Redis | None = None
_async_redis: aioredis.Redis | None = None


def get_sync_redis() -> redis.Redis | None:
    global _sync_redis
    settings = get_settings()
    if not settings.redis_enabled:
        return None
    if _sync_redis is None:
        try:
            _sync_redis = redis.Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
        except Exception as exc:
            logger.warning("Sync Redis init failed: %s", exc)
            return None
    return _sync_redis


def set_sync_redis(client: redis.Redis | None) -> None:
    global _sync_redis
    _sync_redis = client


def get_async_redis() -> aioredis.Redis | None:
    global _async_redis
    settings = get_settings()
    if not settings.redis_enabled:
        return None
    if _async_redis is None:
        try:
            _async_redis = aioredis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
        except Exception as exc:
            logger.warning("Async Redis init failed: %s", exc)
            return None
    return _async_redis


def check_redis_health() -> tuple[bool, str]:
    client = get_sync_redis()
    if client is None:
        return False, "disabled"
    try:
        return (True, "ok") if client.ping() else (False, "ping_failed")
    except Exception as exc:
        return False, f"unavailable:{exc.__class__.__name__}"


def close_sync_redis() -> None:
    global _sync_redis
    if _sync_redis is not None:
        try:
            _sync_redis.close()
        except Exception:
            pass
        _sync_redis = None


async def close_async_redis() -> None:
    global _async_redis
    if _async_redis is not None:
        try:
            await _async_redis.aclose()
        except Exception:
            pass
        _async_redis = None
