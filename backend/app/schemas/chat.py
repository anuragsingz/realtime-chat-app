from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import UserSummary


class AttachmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    storage_key: str
    original_name: str
    mime_type: str
    size_bytes: int
    is_image: bool
    url: str


class ReplyPreview(BaseModel):
    id: int
    sender_id: int | None
    sender_name: str
    content: str
    message_type: str
    is_deleted: bool


class MessageReceiptResponse(BaseModel):
    user_id: int
    delivered_at: datetime | None = None
    read_at: datetime | None = None


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender: UserSummary | None = None
    content: str
    message_type: str
    reply_to: ReplyPreview | None = None
    attachments: list[AttachmentResponse] = []
    client_temp_id: str | None = None
    status: str = "sent"  # sent | delivered | read
    read_by_count: int = 0
    is_edited: bool
    is_deleted: bool
    created_at: datetime
    updated_at: datetime


class SendMessageRequest(BaseModel):
    content: str = Field(default="", max_length=4000)
    reply_to_id: int | None = None
    attachment_ids: list[int] = Field(default_factory=list, max_length=5)
    client_temp_id: str | None = Field(default=None, max_length=64)


class EditMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class ParticipantResponse(BaseModel):
    user: UserSummary
    role: str
    joined_at: datetime
    last_read_message_id: int | None = None


class ConversationResponse(BaseModel):
    id: int
    type: str
    name: str | None = None
    description: str | None = None
    avatar_url: str | None = None
    created_by: int | None = None
    participants: list[ParticipantResponse] = []
    last_message: MessageResponse | None = None
    unread_count: int = 0
    created_at: datetime
    updated_at: datetime


class CreateDirectConversationRequest(BaseModel):
    user_id: int


class CreateGroupRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    member_ids: list[int] = Field(default_factory=list)


class UpdateGroupRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class AddParticipantsRequest(BaseModel):
    user_ids: list[int] = Field(..., min_length=1)


class MarkReadRequest(BaseModel):
    last_read_message_id: int


class MessagesPageResponse(BaseModel):
    items: list[MessageResponse]
    has_more: bool
    next_cursor: int | None = None
