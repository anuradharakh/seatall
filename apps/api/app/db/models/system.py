"""In-app notifications and the activity/audit log — DATA_MODEL.md §2.7."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Identity, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._common import TS, created_at, enum_check, uuid_pk

NOTIFICATION_TYPES = [
    "invited", "rsvp_changed", "suggestion_made", "reminder", "ready_to_book",
    "booking_confirmed", "booking_cancelled", "plan_updated", "plan_cancelled",
    "calendar_reconnect", "memory_suggestion",
]


class Notification(Base):
    """Bell alerts (web only, no push). Delivered live as SSE `notification` events."""

    __tablename__ = "notifications"
    __table_args__ = (
        enum_check("type", NOTIFICATION_TYPES),
        Index("ix_notifications_user_read_created", "user_id", "read_at", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="SET NULL")
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="SET NULL")
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    batch_key: Mapped[str | None] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class ActivityEvent(Base):
    """Audit log + activity feed + analytics funnel."""

    __tablename__ = "activity_events"
    __table_args__ = (
        enum_check("actor_type", ["user", "guest", "agent", "system"]),
        Index("ix_activity_events_plan_id_id", "plan_id", "id"),
        Index("ix_activity_events_group_id_id", "group_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="SET NULL")
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="SET NULL")
    )
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()


__all__ = ["Notification", "ActivityEvent", "NOTIFICATION_TYPES"]
