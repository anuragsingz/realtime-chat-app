from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.routers.deps import get_current_user
from app.schemas.chat import EditMessageRequest, MessageResponse, SendMessageRequest
from app.services.chat_service import ChatService
from app.websocket.manager import ws_manager

router = APIRouter(tags=["Messages"])


@router.post(
    "/conversations/{conv_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conv_id: int,
    payload: SendMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Persist a message and broadcast it over Redis Pub/Sub / WebSockets."""
    svc = ChatService(db)
    msg_dto, participant_ids = svc.persist_message(
        conversation_id=conv_id,
        sender_id=current_user.id,
        content=payload.content,
        reply_to_id=payload.reply_to_id,
        attachment_ids=payload.attachment_ids,
        client_temp_id=payload.client_temp_id,
    )
    await ws_manager.send_to_users(
        participant_ids,
        {"event": "message.new", "data": msg_dto.model_dump(mode="json")},
    )
    return msg_dto


@router.patch("/messages/{message_id}", response_model=MessageResponse)
async def edit_message(
    message_id: int,
    payload: EditMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    svc = ChatService(db)
    msg_dto, participant_ids = svc.edit_message(message_id, current_user.id, payload.content)
    await ws_manager.send_to_users(
        participant_ids,
        {"event": "message.updated", "data": msg_dto.model_dump(mode="json")},
    )
    return msg_dto


@router.delete("/messages/{message_id}", response_model=MessageResponse)
async def delete_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    svc = ChatService(db)
    msg_dto, participant_ids = svc.delete_message(message_id, current_user.id)
    await ws_manager.send_to_users(
        participant_ids,
        {"event": "message.deleted", "data": msg_dto.model_dump(mode="json")},
    )
    return msg_dto
