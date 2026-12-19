from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.conversation import ConversationParticipant
from app.models.user import User
from app.repositories.chat_repo import ChatRepository
from app.routers.deps import get_current_user
from app.schemas.chat import (
    AddParticipantsRequest,
    ConversationResponse,
    CreateDirectConversationRequest,
    CreateGroupRequest,
    MarkReadRequest,
    MessageResponse,
    MessagesPageResponse,
    UpdateGroupRequest,
)
from app.services.chat_service import ChatService, to_message_response
from app.utils.exceptions import AppError
from app.utils.uploads import save_upload_file
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("", response_model=list[ConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationResponse]:
    svc = ChatService(db)
    convs = svc.repo.list_conversations_for_user(current_user.id)
    return [svc.serialize_conversation(c, current_user.id) for c in convs]


@router.post("/direct", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_direct_conversation(
    payload: CreateDirectConversationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    conv = svc.create_or_get_direct(current_user.id, payload.user_id)
    await ws_manager.send_to_users(
        [current_user.id, payload.user_id],
        {"event": "conversation.updated", "data": {"conversation_id": conv.id}},
    )
    return conv


@router.post("/group", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_group_conversation(
    payload: CreateGroupRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    conv = svc.create_group(current_user.id, payload.name, payload.description, payload.member_ids)
    member_ids = [p.user.id for p in conv.participants]
    await ws_manager.send_to_users(
        member_ids,
        {"event": "conversation.updated", "data": {"conversation_id": conv.id}},
    )
    return conv


@router.get("/search/messages", response_model=list[MessageResponse])
def search_messages(
    q: str = Query(..., min_length=1, max_length=120),
    conversation_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageResponse]:
    repo = ChatRepository(db)
    if conversation_id is not None:
        ChatService(db).ensure_member(conversation_id, current_user.id)
    msgs = repo.search_messages(current_user.id, q, conv_id=conversation_id, limit=30)
    return [to_message_response(m) for m in msgs]


@router.get("/{conv_id}", response_model=ConversationResponse)
def get_conversation(
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    svc.ensure_member(conv_id, current_user.id)
    conv = svc.repo.get_conversation(conv_id)
    if not conv:
        raise AppError("Conversation not found.", status_code=404, code="NOT_FOUND")
    return svc.serialize_conversation(conv, current_user.id)


@router.patch("/{conv_id}", response_model=ConversationResponse)
async def update_group(
    conv_id: int,
    payload: UpdateGroupRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    conv = svc.ensure_group_admin(conv_id, current_user.id)
    if payload.name is not None:
        conv.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        conv.description = payload.description.strip() if payload.description else None
    db.commit()
    refreshed = svc.repo.get_conversation(conv_id)
    assert refreshed is not None
    await ws_manager.send_to_users(
        svc.repo.get_participant_ids(conv_id),
        {"event": "conversation.updated", "data": {"conversation_id": conv_id}},
    )
    return svc.serialize_conversation(refreshed, current_user.id)


@router.post("/{conv_id}/avatar", response_model=ConversationResponse)
async def upload_group_avatar(
    conv_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    conv = svc.ensure_group_admin(conv_id, current_user.id)
    storage_key, _name, _mime, _size, _img = await save_upload_file(file, images_only=True)
    settings = get_settings()
    conv.avatar_url = f"{settings.public_base_url}{settings.api_v1_prefix}/uploads/files/{storage_key}"
    db.commit()
    refreshed = svc.repo.get_conversation(conv_id)
    assert refreshed is not None
    await ws_manager.send_to_users(
        svc.repo.get_participant_ids(conv_id),
        {"event": "conversation.updated", "data": {"conversation_id": conv_id}},
    )
    return svc.serialize_conversation(refreshed, current_user.id)


@router.post("/{conv_id}/participants", response_model=ConversationResponse)
async def add_participants(
    conv_id: int,
    payload: AddParticipantsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    svc.ensure_group_admin(conv_id, current_user.id)
    existing = set(svc.repo.get_participant_ids(conv_id))
    for uid in payload.user_ids:
        if uid in existing:
            continue
        if svc.repo.get_user(uid):
            db.add(ConversationParticipant(conversation_id=conv_id, user_id=uid, role="member"))
            existing.add(uid)
    db.commit()
    await ws_manager.send_to_users(
        list(existing),
        {"event": "conversation.updated", "data": {"conversation_id": conv_id}},
    )
    refreshed = svc.repo.get_conversation(conv_id)
    assert refreshed is not None
    return svc.serialize_conversation(refreshed, current_user.id)


@router.delete("/{conv_id}/participants/{target_user_id}", response_model=ConversationResponse)
async def remove_participant(
    conv_id: int,
    target_user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    svc = ChatService(db)
    conv = svc.repo.get_conversation(conv_id)
    if not conv or conv.type != "group":
        raise AppError("Group conversation not found.", status_code=404, code="NOT_FOUND")

    if target_user_id != current_user.id:
        svc.ensure_group_admin(conv_id, current_user.id)

    target_part = svc.repo.get_participant(conv_id, target_user_id)
    if not target_part:
        raise AppError("User is not a member of this group.", status_code=404, code="NOT_MEMBER")

    db.delete(target_part)
    db.commit()

    notify_ids = svc.repo.get_participant_ids(conv_id) + [target_user_id]
    await ws_manager.send_to_users(
        notify_ids,
        {"event": "conversation.updated", "data": {"conversation_id": conv_id}},
    )
    if target_user_id == current_user.id:
        return svc.serialize_conversation(conv, current_user.id)
    refreshed = svc.repo.get_conversation(conv_id)
    assert refreshed is not None
    return svc.serialize_conversation(refreshed, current_user.id)


@router.get("/{conv_id}/messages", response_model=MessagesPageResponse)
def list_messages(
    conv_id: int,
    before_id: int | None = Query(default=None),
    limit: int = Query(default=40, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessagesPageResponse:
    svc = ChatService(db)
    svc.ensure_member(conv_id, current_user.id)
    rows, has_more = svc.repo.list_messages(conv_id, before_id=before_id, limit=limit)
    p_ids = svc.repo.get_participant_ids(conv_id)
    online_map = ws_manager.get_online_map(p_ids)
    items = [to_message_response(m, online_map) for m in rows]
    next_cursor = items[0].id if has_more and items else None
    return MessagesPageResponse(items=items, has_more=has_more, next_cursor=next_cursor)


@router.post("/{conv_id}/read")
async def mark_read(
    conv_id: int,
    payload: MarkReadRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    svc = ChatService(db)
    part = svc.ensure_member(conv_id, current_user.id)
    msg = svc.repo.get_message(payload.last_read_message_id)
    if not msg or msg.conversation_id != conv_id:
        raise AppError("Message not found in conversation.", status_code=404, code="NOT_FOUND")

    if part.last_read_message_id is None or msg.id > part.last_read_message_id:
        part.last_read_message_id = msg.id
        db.commit()

    # Mark receipt for recent messages from others up to last_read_message_id
    repo = ChatRepository(db)
    recent_msgs, _ = repo.list_messages(conv_id, limit=60)
    updated_ids: list[int] = []
    for m in recent_msgs:
        if m.sender_id != current_user.id and m.id <= msg.id:
            repo.upsert_receipt(m.id, current_user.id, read=True)
            updated_ids.append(m.id)

    if updated_ids:
        await ws_manager.send_to_users(
            svc.repo.get_participant_ids(conv_id),
            {
                "event": "receipt.read",
                "data": {
                    "conversation_id": conv_id,
                    "user_id": current_user.id,
                    "message_ids": updated_ids,
                    "last_read_message_id": msg.id,
                },
            },
        )
    return {"marked_count": len(updated_ids)}
