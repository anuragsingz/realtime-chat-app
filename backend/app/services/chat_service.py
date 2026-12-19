from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import ensure_utc, utcnow
from app.models.conversation import Conversation, ConversationParticipant
from app.models.message import Attachment, Message
from app.models.user import User
from app.repositories.chat_repo import ChatRepository, make_direct_key
from app.schemas.auth import UserProfile, UserSummary
from app.schemas.chat import (
    AttachmentResponse,
    ConversationResponse,
    MessageResponse,
    ParticipantResponse,
    ReplyPreview,
)
from app.utils.exceptions import AppError
from app.websocket.manager import ws_manager


def _attachment_url(storage_key: str) -> str:
    return f"{get_settings().public_base_url}{get_settings().api_v1_prefix}/uploads/files/{storage_key}"


def to_user_summary(user: User, is_online: bool | None = None) -> UserSummary:
    online = is_online if is_online is not None else ws_manager.is_user_online(user.id)
    return UserSummary(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        is_online=online,
        last_seen_at=ensure_utc(user.last_seen_at),
    )


def to_user_profile(user: User) -> UserProfile:
    return UserProfile(
        id=user.id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        bio=user.bio,
        avatar_url=user.avatar_url,
        is_online=ws_manager.is_user_online(user.id),
        last_seen_at=ensure_utc(user.last_seen_at),
        created_at=ensure_utc(user.created_at) or utcnow(),
    )


def to_attachment_response(att: Attachment) -> AttachmentResponse:
    return AttachmentResponse(
        id=att.id,
        storage_key=att.storage_key,
        original_name=att.original_name,
        mime_type=att.mime_type,
        size_bytes=att.size_bytes,
        is_image=att.is_image,
        url=_attachment_url(att.storage_key),
    )


def to_message_response(msg: Message, online_map: dict[int, bool] | None = None) -> MessageResponse:
    sender_summary = None
    if msg.sender is not None:
        is_on = online_map.get(msg.sender.id) if online_map else None
        sender_summary = to_user_summary(msg.sender, is_on)

    reply_preview = None
    if msg.reply_to is not None:
        r_sender = msg.reply_to.sender.display_name if msg.reply_to.sender else "Deleted user"
        reply_preview = ReplyPreview(
            id=msg.reply_to.id,
            sender_id=msg.reply_to.sender_id,
            sender_name=r_sender,
            content="This message was deleted" if msg.reply_to.is_deleted else msg.reply_to.content[:140],
            message_type=msg.reply_to.message_type,
            is_deleted=msg.reply_to.is_deleted,
        )

    # Derive delivery status from persisted receipts
    other_receipts = [r for r in (msg.receipts or []) if r.user_id != msg.sender_id]
    read_count = sum(1 for r in other_receipts if r.read_at is not None)
    delivered_count = sum(1 for r in other_receipts if r.delivered_at is not None)
    if read_count > 0:
        status = "read"
    elif delivered_count > 0:
        status = "delivered"
    else:
        status = "sent"

    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        sender=sender_summary,
        content="This message was deleted" if msg.is_deleted else msg.content,
        message_type=msg.message_type,
        reply_to=reply_preview,
        attachments=[] if msg.is_deleted else [to_attachment_response(a) for a in (msg.attachments or [])],
        client_temp_id=msg.client_temp_id,
        status=status,
        read_by_count=read_count,
        is_edited=msg.is_edited,
        is_deleted=msg.is_deleted,
        created_at=ensure_utc(msg.created_at) or utcnow(),
        updated_at=ensure_utc(msg.updated_at) or utcnow(),
    )


class ChatService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ChatRepository(db)

    def ensure_member(self, conv_id: int, user_id: int) -> ConversationParticipant:
        part = self.repo.get_participant(conv_id, user_id)
        if not part:
            raise AppError("Conversation not found or access denied.", status_code=403, code="FORBIDDEN")
        return part

    def ensure_group_admin(self, conv_id: int, user_id: int) -> Conversation:
        conv = self.repo.get_conversation(conv_id)
        if not conv:
            raise AppError("Conversation not found.", status_code=404, code="NOT_FOUND")
        if conv.type != "group":
            raise AppError("This action is only allowed for group chats.", status_code=400, code="NOT_GROUP")
        part = self.ensure_member(conv_id, user_id)
        if part.role != "admin":
            raise AppError("Only group admins can perform this action.", status_code=403, code="ADMIN_REQUIRED")
        return conv

    def serialize_conversation(self, conv: Conversation, viewer_id: int) -> ConversationResponse:
        user_ids = [p.user_id for p in conv.participants]
        online_map = ws_manager.get_online_map(user_ids)
        participants = [
            ParticipantResponse(
                user=to_user_summary(p.user, online_map.get(p.user_id, False)),
                role=p.role,
                joined_at=ensure_utc(p.joined_at) or utcnow(),
                last_read_message_id=p.last_read_message_id,
            )
            for p in conv.participants
        ]
        viewer_part = next((p for p in conv.participants if p.user_id == viewer_id), None)
        last_msg_orm = self.repo.get_last_message(conv.id)
        last_msg = to_message_response(last_msg_orm, online_map) if last_msg_orm else None
        unread = (
            self.repo.count_unread(conv.id, viewer_id, viewer_part.last_read_message_id)
            if viewer_part
            else 0
        )
        return ConversationResponse(
            id=conv.id,
            type=conv.type,
            name=conv.name,
            description=conv.description,
            avatar_url=conv.avatar_url,
            created_by=conv.created_by,
            participants=participants,
            last_message=last_msg,
            unread_count=unread,
            created_at=ensure_utc(conv.created_at) or utcnow(),
            updated_at=ensure_utc(conv.updated_at) or utcnow(),
        )

    def create_or_get_direct(self, current_user_id: int, other_user_id: int) -> ConversationResponse:
        if current_user_id == other_user_id:
            raise AppError("Cannot start a direct chat with yourself.", status_code=400, code="SELF_DM")
        other = self.repo.get_user(other_user_id)
        if not other:
            raise AppError("User not found.", status_code=404, code="USER_NOT_FOUND")
        existing = self.repo.get_direct_conversation(current_user_id, other_user_id)
        if existing:
            return self.serialize_conversation(existing, current_user_id)

        conv = Conversation(
            type="direct",
            created_by=current_user_id,
            direct_key=make_direct_key(current_user_id, other_user_id),
        )
        self.db.add(conv)
        self.db.flush()
        self.db.add_all(
            [
                ConversationParticipant(conversation_id=conv.id, user_id=current_user_id, role="member"),
                ConversationParticipant(conversation_id=conv.id, user_id=other_user_id, role="member"),
            ]
        )
        self.db.commit()
        refreshed = self.repo.get_conversation(conv.id)
        assert refreshed is not None
        return self.serialize_conversation(refreshed, current_user_id)

    def create_group(
        self, creator_id: int, name: str, description: str | None, member_ids: list[int]
    ) -> ConversationResponse:
        conv = Conversation(
            type="group",
            name=name.strip(),
            description=description.strip() if description else None,
            created_by=creator_id,
        )
        self.db.add(conv)
        self.db.flush()

        unique_members = {uid for uid in member_ids if uid != creator_id}
        participants = [ConversationParticipant(conversation_id=conv.id, user_id=creator_id, role="admin")]
        for uid in unique_members:
            if self.repo.get_user(uid):
                participants.append(
                    ConversationParticipant(conversation_id=conv.id, user_id=uid, role="member")
                )
        self.db.add_all(participants)
        self.db.commit()

        refreshed = self.repo.get_conversation(conv.id)
        assert refreshed is not None
        return self.serialize_conversation(refreshed, creator_id)

    def persist_message(
        self,
        *,
        conversation_id: int,
        sender_id: int,
        content: str,
        reply_to_id: int | None = None,
        attachment_ids: list[int] | None = None,
        client_temp_id: str | None = None,
    ) -> tuple[MessageResponse, list[int]]:
        """Persist message atomically BEFORE WebSocket broadcasting."""
        self.ensure_member(conversation_id, sender_id)
        clean_content = content.strip()
        att_ids = attachment_ids or []
        if not clean_content and not att_ids:
            raise AppError("Message content or attachment is required.", status_code=400, code="EMPTY_MESSAGE")

        if reply_to_id is not None:
            reply_msg = self.db.get(Message, reply_to_id)
            if not reply_msg or reply_msg.conversation_id != conversation_id:
                raise AppError("Replied message not found in this conversation.", status_code=404, code="BAD_REPLY")

        attachments: list[Attachment] = []
        for aid in att_ids:
            att = self.repo.get_attachment(aid)
            if not att or att.uploaded_by != sender_id or att.message_id is not None:
                raise AppError("Invalid or already-attached file.", status_code=400, code="INVALID_ATTACHMENT")
            attachments.append(att)

        msg_type = "text"
        if attachments:
            msg_type = "image" if all(a.is_image for a in attachments) else "file"

        msg = Message(
            conversation_id=conversation_id,
            sender_id=sender_id,
            content=clean_content,
            message_type=msg_type,
            reply_to_id=reply_to_id,
            client_temp_id=client_temp_id,
        )
        self.db.add(msg)
        self.db.flush()

        for att in attachments:
            att.message_id = msg.id

        # Bump conversation updated_at so sidebar stays sorted
        conv = self.db.get(Conversation, conversation_id)
        if conv:
            conv.updated_at = utcnow()

        # Advance sender's last_read_message_id so sender's own messages aren't unread
        sender_part = self.repo.get_participant(conversation_id, sender_id)
        if sender_part:
            sender_part.last_read_message_id = msg.id

        self.db.commit()

        full_msg = self.repo.get_message(msg.id)
        assert full_msg is not None
        participant_ids = self.repo.get_participant_ids(conversation_id)
        online_map = ws_manager.get_online_map(participant_ids)
        return to_message_response(full_msg, online_map), participant_ids

    def edit_message(self, message_id: int, user_id: int, new_content: str) -> tuple[MessageResponse, list[int]]:
        msg = self.repo.get_message(message_id)
        if not msg:
            raise AppError("Message not found.", status_code=404, code="NOT_FOUND")
        if msg.sender_id != user_id:
            raise AppError("You can only edit your own messages.", status_code=403, code="FORBIDDEN")
        if msg.is_deleted:
            raise AppError("Cannot edit a deleted message.", status_code=400, code="ALREADY_DELETED")
        msg.content = new_content.strip()
        msg.is_edited = True
        msg.updated_at = utcnow()
        self.db.commit()
        refreshed = self.repo.get_message(msg.id)
        assert refreshed is not None
        return to_message_response(refreshed), self.repo.get_participant_ids(msg.conversation_id)

    def delete_message(self, message_id: int, user_id: int) -> tuple[MessageResponse, list[int]]:
        msg = self.repo.get_message(message_id)
        if not msg:
            raise AppError("Message not found.", status_code=404, code="NOT_FOUND")
        part = self.ensure_member(msg.conversation_id, user_id)
        if msg.sender_id != user_id and part.role != "admin":
            raise AppError("You can only delete your own messages.", status_code=403, code="FORBIDDEN")
        msg.is_deleted = True
        msg.content = ""
        msg.updated_at = utcnow()
        self.db.commit()
        refreshed = self.repo.get_message(msg.id)
        assert refreshed is not None
        return to_message_response(refreshed), self.repo.get_participant_ids(msg.conversation_id)
