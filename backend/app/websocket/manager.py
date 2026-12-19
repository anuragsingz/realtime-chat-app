from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

from app.config import get_settings
from app.services.redis_service import get_async_redis, get_sync_redis

logger = logging.getLogger(__name__)

PUBSUB_CHANNEL = "pulsechat:events"
PRESENCE_KEY_PREFIX = "pulsechat:presence:"


class ConnectionManager:
    """
    Distributed WebSocket connection manager.

    - Supports multiple concurrent sockets per user (browser tabs / mobile / desktop).
    - Publishes events over Redis Pub/Sub so horizontally scaled FastAPI replicas
      can route messages to whichever instance holds the recipient's WebSocket.
    - Tracks online presence in Redis with TTL heartbeats (and falls back gracefully
      to local tracking when Redis is disabled/unreachable in single-node dev/tests).
    """

    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = {}
        self._lock = asyncio.Lock()
        self._subscriber_task: asyncio.Task[None] | None = None
        self._pubsub_active = False

    async def start_pubsub(self) -> None:
        if self._subscriber_task is not None:
            return
        client = get_async_redis()
        if client is None:
            return
        try:
            await client.ping()
        except Exception as exc:
            logger.warning("Redis unavailable at startup; using local WS routing: %s", exc)
            return

        self._subscriber_task = asyncio.create_task(self._listen_pubsub())

    async def stop_pubsub(self) -> None:
        self._pubsub_active = False
        if self._subscriber_task is not None:
            self._subscriber_task.cancel()
            try:
                await self._subscriber_task
            except (asyncio.CancelledError, Exception):
                pass
            self._subscriber_task = None

    async def _listen_pubsub(self) -> None:
        client = get_async_redis()
        if client is None:
            return
        while True:
            pubsub = client.pubsub()
            try:
                await pubsub.subscribe(PUBSUB_CHANNEL)
                self._pubsub_active = True
                logger.info("Subscribed to Redis Pub/Sub channel %s", PUBSUB_CHANNEL)
                async for raw_msg in pubsub.listen():
                    if raw_msg.get("type") != "message":
                        continue
                    data = raw_msg.get("data")
                    if not isinstance(data, str):
                        continue
                    envelope = json.loads(data)
                    target_ids = envelope.get("user_ids", [])
                    payload = envelope.get("payload", {})
                    await self._deliver_local(target_ids, payload)
            except asyncio.CancelledError:
                self._pubsub_active = False
                break
            except Exception as exc:
                self._pubsub_active = False
                logger.warning("Redis Pub/Sub error; reconnecting in 3s: %s", exc)
                await asyncio.sleep(3)
            finally:
                try:
                    await pubsub.unsubscribe(PUBSUB_CHANNEL)
                    await pubsub.aclose()
                except Exception:
                    pass

    async def connect(self, user_id: int, ws: WebSocket) -> bool:
        """Accept socket and register user. Returns True if user transitioned offline -> online."""
        await ws.accept()
        async with self._lock:
            sockets = self._connections.setdefault(user_id, set())
            was_offline = len(sockets) == 0
            sockets.add(ws)
        self.mark_online(user_id)
        return was_offline

    async def disconnect(self, user_id: int, ws: WebSocket) -> bool:
        """Remove socket. Returns True if user now has zero active connections locally."""
        async with self._lock:
            sockets = self._connections.get(user_id)
            if not sockets:
                return True
            sockets.discard(ws)
            if not sockets:
                self._connections.pop(user_id, None)
                self.mark_offline(user_id)
                return True
            return False

    def mark_online(self, user_id: int) -> None:
        settings = get_settings()
        r = get_sync_redis()
        if r is not None:
            try:
                r.setex(f"{PRESENCE_KEY_PREFIX}{user_id}", settings.presence_ttl_seconds, "1")
            except Exception:
                pass

    def mark_offline(self, user_id: int) -> None:
        r = get_sync_redis()
        if r is not None:
            try:
                r.delete(f"{PRESENCE_KEY_PREFIX}{user_id}")
            except Exception:
                pass

    def is_user_online(self, user_id: int) -> bool:
        if user_id in self._connections and len(self._connections[user_id]) > 0:
            return True
        r = get_sync_redis()
        if r is not None:
            try:
                return bool(r.exists(f"{PRESENCE_KEY_PREFIX}{user_id}"))
            except Exception:
                return False
        return False

    def get_online_map(self, user_ids: list[int]) -> dict[int, bool]:
        if not user_ids:
            return {}
        result = {uid: (uid in self._connections and len(self._connections[uid]) > 0) for uid in user_ids}
        offline_candidates = [uid for uid, on in result.items() if not on]
        if offline_candidates:
            r = get_sync_redis()
            if r is not None:
                try:
                    pipe = r.pipeline()
                    for uid in offline_candidates:
                        pipe.exists(f"{PRESENCE_KEY_PREFIX}{uid}")
                    vals = pipe.execute()
                    for uid, val in zip(offline_candidates, vals):
                        if val:
                            result[uid] = True
                except Exception:
                    pass
        return result

    async def _deliver_local(self, user_ids: list[int], payload: dict[str, Any]) -> None:
        text = json.dumps(payload, default=str)
        dead: list[tuple[int, WebSocket]] = []
        async with self._lock:
            targets = [
                (uid, ws)
                for uid in set(user_ids)
                for ws in list(self._connections.get(uid, ()))
            ]
        for uid, ws in targets:
            try:
                await ws.send_text(text)
            except Exception:
                dead.append((uid, ws))
        for uid, ws in dead:
            await self.disconnect(uid, ws)

    async def send_to_users(self, user_ids: list[int], payload: dict[str, Any]) -> None:
        """
        Route an event to the given user IDs across all replicas.
        Uses Redis Pub/Sub when active; otherwise delivers directly in-process.
        """
        if not user_ids:
            return
        unique_ids = list(set(user_ids))
        if self._pubsub_active:
            client = get_async_redis()
            if client is not None:
                try:
                    envelope = json.dumps({"user_ids": unique_ids, "payload": payload}, default=str)
                    await client.publish(PUBSUB_CHANNEL, envelope)
                    return
                except Exception as exc:
                    logger.warning("Redis publish failed; falling back to local send: %s", exc)
        await self._deliver_local(unique_ids, payload)

    async def broadcast_presence(self, user_id: int, is_online: bool, peer_ids: list[int], last_seen_iso: str | None) -> None:
        if not peer_ids:
            return
        await self.send_to_users(
            peer_ids,
            {
                "event": "presence.update",
                "data": {
                    "user_id": user_id,
                    "is_online": is_online,
                    "last_seen_at": last_seen_iso,
                },
            },
        )


ws_manager = ConnectionManager()
