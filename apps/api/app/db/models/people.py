"""People and login — DATA_MODEL.md §2.1."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._common import (
    TEXT_ARRAY,
    TS,
    array_subset_check,
    created_at,
    empty_array,
    enum_check,
    updated_at,
    uuid_pk,
)

DIETARY_VALUES = [
    "vegetarian", "vegan", "gluten_free", "halal", "kosher", "dairy_free", "pescatarian",
]
# Usual times: one value per day and part of day, "monday_morning" … "sunday_evening" (21; UX v2 B-V3, 2026-11-01).
# They replaced weekday_/weekend_ values (migration 0011 turned each into its days).
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PARTS_OF_DAY = ("morning", "afternoon", "evening")
PREFERRED_TIME_VALUES = [f"{d}_{p}" for d in WEEKDAYS for p in PARTS_OF_DAY]


class User(Base):
    """Users. Rows are anonymized on account deletion, never hard-deleted, so
    messages, bookings and audit rows keep a valid reference."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("char_length(full_name) BETWEEN 1 AND 100", name="full_name_length"),
        CheckConstraint("char_length(display_name) BETWEEN 1 AND 50", name="display_name_length"),
        CheckConstraint("handle ~ '^[a-z0-9_]{3,30}$'", name="handle_format"),
        CheckConstraint("phone_e164 IS NULL OR phone_e164 ~ '^\\+[1-9][0-9]{6,14}$'", name="phone_e164_format"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_nonnegative"),
        enum_check("status", ["active", "locked", "deleted"]),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    google_sub: Mapped[str | None] = mapped_column(Text, unique=True)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    handle: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    photo_url: Mapped[str | None] = mapped_column(Text)
    phone_e164: Mapped[str | None] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'America/Chicago'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(TS)
    last_login_at: Mapped[datetime | None] = mapped_column(TS)
    deleted_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    refresh_token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    user_agent: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class UserPreferences(Base):
    """One row per user. NULL list = never answered; '{}' = answered "none"."""

    __tablename__ = "user_preferences"
    __table_args__ = (
        array_subset_check("dietary", DIETARY_VALUES),
        array_subset_check("preferred_times", PREFERRED_TIME_VALUES),
        CheckConstraint("budget_tier IS NULL OR budget_tier BETWEEN 1 AND 4", name="budget_tier_range"),
        CheckConstraint(
            "(home_lat IS NULL) = (home_lng IS NULL)", name="home_coordinates_both_or_neither"
        ),
        CheckConstraint(
            "cuisines_like IS NULL OR cuisines_dislike IS NULL OR NOT (cuisines_like && cuisines_dislike)",
            name="cuisines_like_dislike_disjoint",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    dietary: Mapped[list[str] | None] = mapped_column(TEXT_ARRAY)
    cuisines_like: Mapped[list[str] | None] = mapped_column(TEXT_ARRAY)
    cuisines_dislike: Mapped[list[str] | None] = mapped_column(TEXT_ARRAY)
    vibes: Mapped[list[str] | None] = mapped_column(TEXT_ARRAY)
    activity_interests: Mapped[list[str] | None] = mapped_column(TEXT_ARRAY)
    budget_tier: Mapped[int | None] = mapped_column(SmallInteger)
    home_address: Mapped[str | None] = mapped_column(Text)
    home_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    home_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    home_area: Mapped[str | None] = mapped_column(Text)
    home_city: Mapped[str | None] = mapped_column(Text)
    preferred_times: Mapped[list[str] | None] = mapped_column(TEXT_ARRAY)
    declined_fields: Mapped[list[str]] = mapped_column(TEXT_ARRAY, nullable=False, server_default=empty_array())
    field_meta: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Friend(Base):
    """People a user has added (v9 GR-15): one-sided, no request/accept flow.

    Friends shown in the app = this table ∪ everyone the user shares a group with
    (derived by query, not stored). Contacts sync stores only matches with existing
    SeatAll users — never the raw address book.
    """

    __tablename__ = "friends"
    __table_args__ = (
        CheckConstraint("user_id <> friend_id", name="not_self"),
        enum_check("source", ["contacts", "handle"]),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    friend_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    source: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at()


class CalendarConnection(Base):
    """Busy times are fetched live and never stored."""

    __tablename__ = "calendar_connections"
    __table_args__ = (
        enum_check("provider", ["google"]),
        enum_check("status", ["active", "expired", "revoked"]),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'google'"))
    account_email: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_refresh_token: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    kms_key_version: Mapped[str] = mapped_column(Text, nullable=False)
    selected_calendar_ids: Mapped[list[str]] = mapped_column(
        TEXT_ARRAY, nullable=False, server_default=text("'{primary}'::text[]")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    last_synced_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Consent(Base):
    __tablename__ = "consents"
    __table_args__ = (enum_check("kind", ["terms", "privacy", "calendar", "memory"]),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    granted_at: Mapped[datetime] = mapped_column(TS, nullable=False, server_default=text("now()"))
    revoked_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class Mood(Base):
    """A saved mood board (UX refresh B5): pictures you picked, their vibes in our words and a few words of
    context. Private to its owner; it shapes a request to SeatAll, it never searches by itself."""

    __tablename__ = "moods"
    __table_args__ = (
        CheckConstraint("char_length(title) BETWEEN 1 AND 60", name="title_length"),
        CheckConstraint("context IS NULL OR char_length(context) <= 200", name="context_length"),
        CheckConstraint("cardinality(pictures) BETWEEN 1 AND 12", name="pictures_count"),
        CheckConstraint("cardinality(vibes) <= 5", name="vibes_count"),
        Index("ix_moods_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    pictures: Mapped[list[str]] = mapped_column(TEXT_ARRAY, nullable=False)   # keys of the app's built-in pictures
    vibes: Mapped[list[str]] = mapped_column(TEXT_ARRAY, nullable=False, server_default=empty_array())
    context: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


__all__ = [
    "User", "UserSession", "PasswordResetToken", "UserPreferences", "Mood",
    "Friend", "CalendarConnection", "Consent",
    "DIETARY_VALUES", "PREFERRED_TIME_VALUES",
]
