"""Conversations and messages — DATA_MODEL.md §2.5.

One table serves the 1:1 chat with SeatAll (kind=assistant), the group thread
per plan (kind=plan) and Friends-tab group chats (kind=group).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text  # `text` is also a Message column name
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._common import TS, created_at, enum_check, updated_at, uuid_pk


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        enum_check("kind", ["assistant", "plan", "group"]),
        CheckConstraint(
            "(kind = 'assistant' AND owner_user_id IS NOT NULL AND plan_id IS NULL AND group_id IS NULL)"
            " OR (kind = 'plan' AND plan_id IS NOT NULL AND owner_user_id IS NULL AND group_id IS NULL)"
            " OR (kind = 'group' AND group_id IS NOT NULL AND owner_user_id IS NULL AND plan_id IS NULL)",
            name="key_matches_kind",
        ),
        Index(
            "uq_conversations_one_assistant_per_user",
            "owner_user_id",
            unique=True,
            postgresql_where=sql_text("kind = 'assistant'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), unique=True
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), unique=True
    )
    # Denormalized pointer for list ordering; no FK to avoid a messages <-> conversations cycle.
    last_message_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Message(Base):
    """`id` orders messages and is the SSE event ID used for reconnect replay."""

    __tablename__ = "messages"
    __table_args__ = (
        enum_check("sender_type", ["user", "guest", "agent", "system"]),
        enum_check("card_type", ["options", "vote", "rsvp", "suggestion", "booking", "availability", "recap"]),
        CheckConstraint(
            "(sender_type <> 'user' OR sender_user_id IS NOT NULL)"
            " AND (sender_type <> 'guest' OR sender_guest_id IS NOT NULL)",
            name="sender_matches_type",
        ),
        CheckConstraint(
            "deleted_at IS NOT NULL OR text IS NOT NULL OR card IS NOT NULL",
            name="has_content",
        ),
        CheckConstraint("text IS NULL OR char_length(text) <= 2000", name="text_length"),
        UniqueConstraint("conversation_id", "client_msg_id"),
        Index("ix_messages_conversation_id_id", "conversation_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="SET NULL"), index=True
    )
    sender_type: Mapped[str] = mapped_column(Text, nullable=False)
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    sender_guest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("guests.id", ondelete="RESTRICT")
    )
    text: Mapped[str | None] = mapped_column(Text)
    card: Mapped[dict | None] = mapped_column(JSONB)
    card_type: Mapped[str | None] = mapped_column(Text)
    mentions_agent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sql_text("false"))
    reply_to_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("messages.id", ondelete="SET NULL")
    )
    client_msg_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    deleted_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class ConversationRead(Base):
    """How far one person has read one conversation (unread counts, UX refresh B1). Private to that person:
    nobody else sees it, so it isn't a read receipt (CV-12)."""

    __tablename__ = "conversation_reads"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Messages up to and including this id are read; no FK, like conversations.last_message_id.
    last_read_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = updated_at()


__all__ = ["Conversation", "ConversationRead", "Message"]
