from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.database import utcnow
from app.models.conversation import Conversation, ConversationParticipant
from app.models.message import Attachment, Message, MessageReceipt, RefreshToken
from app.models.user import User


def make_direct_key(user_a: int, user_b: int) -> str:
    low, high = sorted((user_a, user_b))
    return f"{low}:{high}"


class ChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Users ---
    def get_user(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def get_user_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(func.lower(User.email) == email.lower()))

    def get_user_by_username(self, username: str) -> User | None:
        return self.db.scalar(select(User).where(func.lower(User.username) == username.lower()))

    def search_users(self, query: str, exclude_user_id: int, limit: int = 20) -> list[User]:
        stmt = select(User).where(User.id != exclude_user_id)
        if query.strip():
            pattern = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    User.username.ilike(pattern),
                    User.display_name.ilike(pattern),
                    User.email.ilike(pattern),
                )
            )
        return list(self.db.scalars(stmt.order_by(User.display_name.asc()).limit(limit)).all())

    def touch_last_seen(self, user_id: int) -> None:
        user = self.db.get(User, user_id)
        if user:
            user.last_seen_at = utcnow()
            self.db.commit()

    # --- Refresh tokens ---
    def store_refresh_token(
        self, user_id: int, token_hash: str, expires_at, user_agent: str | None = None
    ) -> RefreshToken:
        rec = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            user_agent=(user_agent or "")[:255] or None,
        )
        self.db.add(rec)
        self.db.commit()
        return rec

    def get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        return self.db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))

    def revoke_refresh_token(self, record: RefreshToken) -> None:
        record.revoked_at = utcnow()
        self.db.commit()

    def revoke_all_user_tokens(self, user_id: int) -> None:
        stmt = select(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        )
        now = utcnow()
        for tok in self.db.scalars(stmt).all():
            tok.revoked_at = now
        self.db.commit()

    # --- Conversations ---
    def get_conversation(self, conv_id: int) -> Conversation | None:
        stmt = (
            select(Conversation)
            .where(Conversation.id == conv_id)
            .options(joinedload(Conversation.participants).joinedload(ConversationParticipant.user))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_direct_conversation(self, user_a: int, user_b: int) -> Conversation | None:
        key = make_direct_key(user_a, user_b)
        stmt = (
            select(Conversation)
            .where(Conversation.direct_key == key)
            .options(joinedload(Conversation.participants).joinedload(ConversationParticipant.user))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_participant(self, conv_id: int, user_id: int) -> ConversationParticipant | None:
        stmt = select(ConversationParticipant).where(
            ConversationParticipant.conversation_id == conv_id,
            ConversationParticipant.user_id == user_id,
        )
        return self.db.scalar(stmt)

    def get_participant_ids(self, conv_id: int) -> list[int]:
        stmt = select(ConversationParticipant.user_id).where(
            ConversationParticipant.conversation_id == conv_id
        )
        return list(self.db.scalars(stmt).all())

    def get_peer_user_ids(self, user_id: int) -> list[int]:
        """Return all users sharing at least one conversation with user_id."""
        subq = select(ConversationParticipant.conversation_id).where(
            ConversationParticipant.user_id == user_id
        )
        stmt = (
            select(ConversationParticipant.user_id)
            .where(
                ConversationParticipant.conversation_id.in_(subq),
                ConversationParticipant.user_id != user_id,
            )
            .distinct()
        )
        return list(self.db.scalars(stmt).all())

    def list_conversations_for_user(self, user_id: int) -> list[Conversation]:
        subq = select(ConversationParticipant.conversation_id).where(
            ConversationParticipant.user_id == user_id
        )
        stmt = (
            select(Conversation)
            .where(Conversation.id.in_(subq))
            .options(joinedload(Conversation.participants).joinedload(ConversationParticipant.user))
            .order_by(Conversation.updated_at.desc())
        )
        return list(self.db.execute(stmt).unique().scalars().all())

    # --- Messages ---
    def get_message(self, message_id: int) -> Message | None:
        stmt = (
            select(Message)
            .where(Message.id == message_id)
            .options(
                joinedload(Message.sender),
                joinedload(Message.reply_to).joinedload(Message.sender),
                joinedload(Message.attachments),
                joinedload(Message.receipts),
            )
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_last_message(self, conv_id: int) -> Message | None:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conv_id)
            .options(
                joinedload(Message.sender),
                joinedload(Message.reply_to).joinedload(Message.sender),
                joinedload(Message.attachments),
                joinedload(Message.receipts),
            )
            .order_by(Message.id.desc())
            .limit(1)
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_messages(
        self, conv_id: int, before_id: int | None = None, limit: int = 40
    ) -> tuple[list[Message], bool]:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conv_id)
            .options(
                joinedload(Message.sender),
                joinedload(Message.reply_to).joinedload(Message.sender),
                joinedload(Message.attachments),
                joinedload(Message.receipts),
            )
        )
        if before_id is not None:
            stmt = stmt.where(Message.id < before_id)
        stmt = stmt.order_by(Message.id.desc()).limit(limit + 1)
        rows = list(self.db.execute(stmt).unique().scalars().all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        rows.reverse()  # chronological order for chat UI
        return rows, has_more

    def count_unread(self, conv_id: int, user_id: int, last_read_message_id: int | None) -> int:
        stmt = select(func.count(Message.id)).where(
            Message.conversation_id == conv_id,
            Message.sender_id != user_id,
            Message.is_deleted.is_(False),
        )
        if last_read_message_id is not None:
            stmt = stmt.where(Message.id > last_read_message_id)
        return int(self.db.scalar(stmt) or 0)

    def search_messages(self, user_id: int, query: str, conv_id: int | None = None, limit: int = 30) -> list[Message]:
        subq = select(ConversationParticipant.conversation_id).where(
            ConversationParticipant.user_id == user_id
        )
        pattern = f"%{query.strip()}%"
        stmt = (
            select(Message)
            .where(
                Message.conversation_id.in_(subq),
                Message.is_deleted.is_(False),
                Message.content.ilike(pattern),
            )
            .options(
                joinedload(Message.sender),
                joinedload(Message.attachments),
                joinedload(Message.receipts),
                joinedload(Message.reply_to).joinedload(Message.sender),
            )
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        if conv_id is not None:
            stmt = stmt.where(Message.conversation_id == conv_id)
        return list(self.db.execute(stmt).unique().scalars().all())

    def upsert_receipt(self, message_id: int, user_id: int, *, delivered: bool = False, read: bool = False) -> MessageReceipt:
        rec = self.db.scalar(
            select(MessageReceipt).where(
                MessageReceipt.message_id == message_id, MessageReceipt.user_id == user_id
            )
        )
        now = utcnow()
        if rec is None:
            rec = MessageReceipt(
                message_id=message_id,
                user_id=user_id,
                delivered_at=now if (delivered or read) else None,
                read_at=now if read else None,
            )
            self.db.add(rec)
        else:
            if (delivered or read) and rec.delivered_at is None:
                rec.delivered_at = now
            if read and rec.read_at is None:
                rec.read_at = now
        self.db.commit()
        return rec

    def get_attachment(self, attachment_id: int) -> Attachment | None:
        return self.db.get(Attachment, attachment_id)
