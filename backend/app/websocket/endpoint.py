from __future__ import annotations

import json
import logging

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.database import get_session_factory, utcnow
from app.models.user import User
from app.repositories.chat_repo import ChatRepository
from app.services.chat_service import ChatService
from app.utils.exceptions import AppError
from app.utils.security import decode_access_token
from app.websocket.manager import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["WebSocket"])


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str = Query(default="")) -> None:
    """
    Authenticated real-time WebSocket endpoint.
    Supports events:
    - ping -> pong (also refreshes Redis presence TTL)
    - message.send -> persists to DB BEFORE broadcasting to conversation participants
    - typing.start / typing.stop -> ephemeral broadcast to other participants
    - receipt.delivered / receipt.read -> persists receipt & notifies sender
    - call.offer / call.answer / call.ice / call.reject / call.end -> WebRTC signaling
    """
    if not token:
        await ws.close(code=4401, reason="Missing access token")
        return

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        await ws.close(code=4401, reason="Invalid or expired token")
        return

    session = get_session_factory()()
    try:
        user = session.get(User, user_id)
        if not user:
            await ws.close(code=4401, reason="User not found")
            return
        peer_ids = ChatRepository(session).get_peer_user_ids(user_id)
    finally:
        session.close()

    became_online = await ws_manager.connect(user_id, ws)
    if became_online:
        await ws_manager.broadcast_presence(user_id, True, peer_ids, None)

    try:
        while True:
            raw = await ws.receive_text()
            try:
                envelope = json.loads(raw)
                event = envelope.get("event")
                data = envelope.get("data") or {}
            except (json.JSONDecodeError, AttributeError):
                await ws.send_text(
                    json.dumps({"event": "error", "data": {"message": "Invalid JSON message"}})
                )
                continue

            if event == "ping":
                ws_manager.mark_online(user_id)
                await ws.send_text(json.dumps({"event": "pong", "data": {}}))
                continue

            db = get_session_factory()()
            try:
                svc = ChatService(db)
                if event == "message.send":
                    conv_id = int(data["conversation_id"])
                    msg_dto, participant_ids = svc.persist_message(
                        conversation_id=conv_id,
                        sender_id=user_id,
                        content=str(data.get("content", "")),
                        reply_to_id=data.get("reply_to_id"),
                        attachment_ids=data.get("attachment_ids") or [],
                        client_temp_id=data.get("client_temp_id"),
                    )
                    # Persist-first acknowledgement to sender
                    await ws.send_text(
                        json.dumps(
                            {
                                "event": "message.ack",
                                "data": {
                                    "client_temp_id": msg_dto.client_temp_id,
                                    "message_id": msg_dto.id,
                                    "conversation_id": conv_id,
                                },
                            },
                            default=str,
                        )
                    )
                    await ws_manager.send_to_users(
                        participant_ids,
                        {"event": "message.new", "data": msg_dto.model_dump(mode="json")},
                    )

                elif event in ("typing.start", "typing.stop"):
                    conv_id = int(data["conversation_id"])
                    svc.ensure_member(conv_id, user_id)
                    others = [uid for uid in svc.repo.get_participant_ids(conv_id) if uid != user_id]
                    await ws_manager.send_to_users(
                        others,
                        {
                            "event": event,
                            "data": {"conversation_id": conv_id, "user_id": user_id},
                        },
                    )

                elif event == "receipt.delivered":
                    msg_id = int(data["message_id"])
                    msg = svc.repo.get_message(msg_id)
                    if msg:
                        svc.ensure_member(msg.conversation_id, user_id)
                        if msg.sender_id != user_id:
                            svc.repo.upsert_receipt(msg_id, user_id, delivered=True)
                            await ws_manager.send_to_users(
                                [msg.sender_id] if msg.sender_id else [],
                                {
                                    "event": "receipt.delivered",
                                    "data": {
                                        "conversation_id": msg.conversation_id,
                                        "message_id": msg_id,
                                        "user_id": user_id,
                                    },
                                },
                            )

                elif event == "receipt.read":
                    conv_id = int(data["conversation_id"])
                    last_id = int(data["last_read_message_id"])
                    part = svc.ensure_member(conv_id, user_id)
                    if part.last_read_message_id is None or last_id > part.last_read_message_id:
                        part.last_read_message_id = last_id
                        db.commit()
                    recent, _ = svc.repo.list_messages(conv_id, limit=60)
                    read_ids: list[int] = []
                    for m in recent:
                        if m.sender_id != user_id and m.id <= last_id:
                            svc.repo.upsert_receipt(m.id, user_id, read=True)
                            read_ids.append(m.id)
                    if read_ids:
                        await ws_manager.send_to_users(
                            svc.repo.get_participant_ids(conv_id),
                            {
                                "event": "receipt.read",
                                "data": {
                                    "conversation_id": conv_id,
                                    "user_id": user_id,
                                    "message_ids": read_ids,
                                    "last_read_message_id": last_id,
                                },
                            },
                        )

                elif event in ("call.offer", "call.answer", "call.ice", "call.reject", "call.end"):
                    conv_id = int(data["conversation_id"])
                    svc.ensure_member(conv_id, user_id)
                    to_user_id = data.get("to_user_id")
                    if to_user_id is not None:
                        target_ids = [int(to_user_id)]
                        # Verify target is actually in the conversation
                        member_ids = set(svc.repo.get_participant_ids(conv_id))
                        target_ids = [uid for uid in target_ids if uid in member_ids and uid != user_id]
                    else:
                        target_ids = [uid for uid in svc.repo.get_participant_ids(conv_id) if uid != user_id]

                    if target_ids:
                        caller = db.get(User, user_id)
                        forward_payload: dict = {
                            "conversation_id": conv_id,
                            "from_user_id": user_id,
                            "from_user_name": caller.display_name if caller else "User",
                            "from_avatar_url": caller.avatar_url if caller else None,
                        }
                        for field in ("call_type", "sdp", "candidate", "reason"):
                            if field in data:
                                forward_payload[field] = data[field]
                        await ws_manager.send_to_users(
                            target_ids,
                            {"event": event, "data": forward_payload},
                        )

                else:
                    await ws.send_text(
                        json.dumps({"event": "error", "data": {"message": f"Unknown event: {event}"}})
                    )
            except AppError as exc:
                await ws.send_text(
                    json.dumps({"event": "error", "data": {"code": exc.code, "message": exc.message}})
                )
            except Exception as exc:
                logger.warning("WebSocket event error: %s", exc)
                await ws.send_text(
                    json.dumps({"event": "error", "data": {"message": "Failed to process event"}})
                )
            finally:
                db.close()

    except WebSocketDisconnect:
        pass
    finally:
        went_offline = await ws_manager.disconnect(user_id, ws)
        if went_offline:
            db = get_session_factory()()
            try:
                repo = ChatRepository(db)
                repo.touch_last_seen(user_id)
                peers = repo.get_peer_user_ids(user_id)
            finally:
                db.close()
            await ws_manager.broadcast_presence(user_id, False, peers, utcnow().isoformat())
