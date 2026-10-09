"""Groups — DATA_MODEL.md §2.2."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._common import TEXT_ARRAY, TS, created_at, empty_array, enum_check, updated_at, uuid_pk


class Group(Base):
    __tablename__ = "groups"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="name_length"),
        enum_check("status", ["active", "archived"]),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    # Other names members use for the group ("wine night") — used to resolve group references.
    aliases: Mapped[list[str]] = mapped_column(TEXT_ARRAY, nullable=False, server_default=empty_array())
    recurring: Mapped[dict | None] = mapped_column(JSONB)
    # Structured defaults: {"budget_tier": 3, "home_area": "West Loop", "vibe": [...], "split": "even",
    #  "source": "inferred"} (source present only when SeatAll learned them; confirm before use)
    norms: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    summary: Mapped[str | None] = mapped_column(Text)
    last_meetup_at: Mapped[datetime | None] = mapped_column(TS)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class GroupMember(Base):
    """Groups require accounts. One admin per group for now (partial unique index)."""

    __tablename__ = "group_members"
    __table_args__ = (
        enum_check("role", ["admin", "member"]),
        enum_check("status", ["invited", "active", "left"]),
        Index(
            "uq_group_members_one_admin",
            "group_id",
            unique=True,
            postgresql_where=text("role = 'admin'"),
        ),
    )

    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'member'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'invited'"))
    joined_at: Mapped[datetime | None] = mapped_column(TS)
    left_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


__all__ = ["Group", "GroupMember"]
