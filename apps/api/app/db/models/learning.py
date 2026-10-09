"""Long-term memory tables we own — DATA_MODEL.md §2.6.

Loose facts (notes, group facts) live in LangGraph's PostgresStore, not here.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Numeric, SmallInteger, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._common import TS, created_at, enum_check, updated_at, uuid_pk


class UserSignal(Base):
    """Learned from RSVPs, chosen/rejected options, feedback, attendance (nightly)."""

    __tablename__ = "user_signals"
    __table_args__ = (
        CheckConstraint("weight BETWEEN 0 AND 1", name="weight_range"),
        CheckConstraint("evidence_count >= 1", name="evidence_count_positive"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    signal: Mapped[str] = mapped_column(Text, primary_key=True)
    weight: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    last_seen_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class MemorySuggestion(Base):
    """Profile change waiting for the person's own approval."""

    __tablename__ = "memory_suggestions"
    __table_args__ = (
        enum_check("status", ["pending", "accepted", "dismissed"]),
        Index("ix_memory_suggestions_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="SET NULL")
    )
    field: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    resolved_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class VenueFeedback(Base):
    """Private 👍/👎 after the event."""

    __tablename__ = "venue_feedback"
    __table_args__ = (
        CheckConstraint("rating IN (-1, 1)", name="rating_valid"),
        CheckConstraint("comment IS NULL OR char_length(comment) <= 500", name="comment_length"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


__all__ = ["UserSignal", "MemorySuggestion", "VenueFeedback"]
