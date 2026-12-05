"""Plans, participants, suggestions, availability, options, bookings, Luma
registrations and summaries — DATA_MODEL.md §2.3."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._common import TEXT_ARRAY, TS, created_at, empty_array, enum_check, updated_at, uuid_pk

PLAN_STATUSES = ["draft", "planning", "ready_to_book", "booked", "completed", "cancelled"]
REJECTION_REASONS = ["too_far", "too_pricey", "cuisine", "vibe", "dietary", "been_there", "other"]


class Plan(Base):
    """Also the LangGraph thread_id for the plan's short-term memory."""

    __tablename__ = "plans"
    __table_args__ = (
        enum_check("status", PLAN_STATUSES),
        enum_check("intent", ["dining", "event", "surprise"]),
        enum_check("category", ["dining", "event"]),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint("end_at IS NULL OR start_at IS NULL OR end_at > start_at", name="end_after_start"),
        CheckConstraint("party_size IS NULL OR party_size > 0", name="party_size_positive"),
        CheckConstraint("budget_tier IS NULL OR budget_tier BETWEEN 1 AND 4", name="budget_tier_range"),
        Index("ix_plans_organizer_status", "organizer_id", "status"),
        Index("ix_plans_group_status", "group_id", "status"),
        Index("ix_plans_thread_id_status", "thread_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="SET NULL")
    )
    # The chat (LangGraph thread) this plan was made in; how a chat finds its current plan.
    thread_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'draft'"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    intent: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    subcategory: Mapped[str | None] = mapped_column(Text)
    occasion: Mapped[str | None] = mapped_column(Text)
    honoree_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    start_at: Mapped[datetime | None] = mapped_column(TS)
    end_at: Mapped[datetime | None] = mapped_column(TS)
    timezone: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'America/Chicago'"))
    time_flexibility: Mapped[str | None] = mapped_column(Text)
    area_preference: Mapped[str | None] = mapped_column(Text)
    party_size: Mapped[int | None] = mapped_column(Integer)
    budget_tier: Mapped[int | None] = mapped_column(SmallInteger)
    vibes: Mapped[list[str]] = mapped_column(TEXT_ARRAY, nullable=False, server_default=empty_array())
    # plans <-> plan_options reference each other; use_alter adds this FK after both tables exist.
    selected_option_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("plan_options.id", ondelete="SET NULL", use_alter=True, name="fk_plans_selected_option_id_plan_options"),
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    completed_at: Mapped[datetime | None] = mapped_column(TS)
    cancelled_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PlanParticipant(Base):
    """A member (user_id) or a guest (guest_id) — exactly one."""

    __tablename__ = "plan_participants"
    __table_args__ = (
        CheckConstraint("(user_id IS NULL) <> (guest_id IS NULL)", name="user_xor_guest"),
        enum_check("response_status", ["pending", "accepted", "declined"]),
        enum_check("plan_prefs_source", ["self", "stated_by_friend"]),
        CheckConstraint("plus_ones BETWEEN 0 AND 10", name="plus_ones_range"),
        UniqueConstraint("plan_id", "user_id"),
        UniqueConstraint("plan_id", "guest_id"),
        UniqueConstraint("plan_id", "id"),  # target for plan_votes composite FK
        Index(
            "uq_plan_participants_one_organizer",
            "plan_id",
            unique=True,
            postgresql_where=text("is_organizer"),
        ),
        Index("ix_plan_participants_user_status", "user_id", "response_status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    guest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("guests.id", ondelete="CASCADE")
    )
    is_organizer: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    response_status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    responded_at: Mapped[datetime | None] = mapped_column(TS)
    plus_ones: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    plan_prefs: Mapped[dict | None] = mapped_column(JSONB)
    plan_prefs_source: Mapped[str | None] = mapped_column(Text)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    last_reminded_at: Mapped[datetime | None] = mapped_column(TS)
    # first opened the plan (its screen, its plan chat or the group chat it lives in): until then it's an invitation
    seen_at: Mapped[datetime | None] = mapped_column(TS)
    attended: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PlanSuggestion(Base):
    """'Suggest a change' — the organizer decides (no voting)."""

    __tablename__ = "plan_suggestions"
    __table_args__ = (
        enum_check("kind", ["time", "venue", "other"]),
        enum_check("status", ["open", "accepted", "dismissed"]),
        CheckConstraint("note IS NULL OR char_length(note) <= 500", name="note_length"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_participants.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_start_at: Mapped[datetime | None] = mapped_column(TS)
    proposed_option_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_options.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    resolved_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created_at()


class AvailabilitySlot(Base):
    """Times a participant offers for a plan (members without a calendar, guests)."""

    __tablename__ = "availability_slots"
    __table_args__ = (CheckConstraint("end_at > start_at", name="end_after_start"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_participants.id", ondelete="CASCADE"), nullable=False
    )
    start_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    end_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    created_at: Mapped[datetime] = created_at()


class PlanOption(Base):
    """Candidate venues (Google Places) and events (Luma; the stored events list, source 'events')."""

    __tablename__ = "plan_options"
    __table_args__ = (
        enum_check("source", ["google_places", "luma", "events"]),
        enum_check("rejected_reason", REJECTION_REASONS),
        CheckConstraint("price_tier IS NULL OR price_tier BETWEEN 1 AND 4", name="price_tier_range"),
        CheckConstraint("rank >= 1", name="rank_positive"),
        CheckConstraint("match_score BETWEEN 0 AND 100", name="match_score_range"),
        UniqueConstraint("plan_id", "source", "external_id"),
        UniqueConstraint("plan_id", "id"),  # target for plan_votes composite FK
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    area: Mapped[str | None] = mapped_column(Text)
    price_tier: Mapped[int | None] = mapped_column(SmallInteger)
    rank: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    match_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    match_reasons: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    snapshot_at: Mapped[datetime] = mapped_column(TS, nullable=False, server_default=text("now()"))
    rejected_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PlanVote(Base):
    """Advisory vote: one per participant per plan, can be changed (decision 2026-10-08).

    The option with the most votes is "leading"; the organizer sees Book on it
    (ties: on each tied option). No deadline, no automatic booking at a threshold.
    Composite FKs guarantee the voter and the option belong to the same plan.
    """

    __tablename__ = "plan_votes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "participant_id"],
            ["plan_participants.plan_id", "plan_participants.id"],
            ondelete="CASCADE",
            name="fk_plan_votes_participant_same_plan",
        ),
        ForeignKeyConstraint(
            ["plan_id", "option_id"],
            ["plan_options.plan_id", "plan_options.id"],
            ondelete="CASCADE",
            name="fk_plan_votes_option_same_plan",
        ),
        Index("ix_plan_votes_plan_option", "plan_id", "option_id"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    option_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Booking(Base):
    """Dining reservations through a provider (apps/fake_booking for now)."""

    __tablename__ = "bookings"
    __table_args__ = (
        enum_check("provider", ["mock", "opentable"]),
        enum_check("status", ["held", "confirmed", "failed", "not_reservable", "cancelled"]),
        enum_check("cancelled_reason", ["by_user", "by_venue"]),
        enum_check("provider_status", ["confirmed", "cancelled"]),
        CheckConstraint("party_size > 0", name="party_size_positive"),
        CheckConstraint("cancellation_fee_cents >= 0", name="cancellation_fee_nonnegative"),
        CheckConstraint("deposit_cents >= 0", name="deposit_nonnegative"),
        CheckConstraint("char_length(special_requests) <= 500", name="special_requests_length"),
        CheckConstraint("booking_phone_e164 ~ '^\\+[1-9][0-9]{6,14}$'", name="booking_phone_e164_format"),
        Index(
            "uq_bookings_one_active_per_option",
            "plan_id",
            "option_id",
            unique=True,
            postgresql_where=text("status IN ('held', 'confirmed')"),
        ),
        Index("ix_bookings_status_hold_expires_at", "status", "hold_expires_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    option_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_options.id", ondelete="RESTRICT"), nullable=False
    )
    booked_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'mock'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'held'"))
    start_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    party_size: Mapped[int] = mapped_column(Integer, nullable=False)
    hold_expires_at: Mapped[datetime | None] = mapped_column(TS)
    booking_phone_e164: Mapped[str] = mapped_column(Text, nullable=False)
    confirmation_number: Mapped[str | None] = mapped_column(Text)
    deposit_cents: Mapped[int | None] = mapped_column(Integer)
    cancellation_policy: Mapped[dict | None] = mapped_column(JSONB)
    deep_link: Mapped[str | None] = mapped_column(Text)
    provider_venue_id: Mapped[str | None] = mapped_column(Text)
    provider_hold_id: Mapped[str | None] = mapped_column(Text)
    external_ref: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    cancelled_reason: Mapped[str | None] = mapped_column(Text)
    end_at: Mapped[datetime | None] = mapped_column(TS)
    confirmed_at: Mapped[datetime | None] = mapped_column(TS)
    cancelled_at: Mapped[datetime | None] = mapped_column(TS)
    cancellation_fee_cents: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, server_default=text("'USD'"))
    provider_slot_id: Mapped[str | None] = mapped_column(Text)
    provider_status: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(TS)
    special_requests: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PendingAction(Base):
    """An action the agent proposed that waits for the person's own "yes" (never for a flag the model sets)."""

    __tablename__ = "pending_actions"
    __table_args__ = (
        enum_check("kind", ["book", "cancel_booking", "cancel_plan", "reschedule", "hand_off"]),
        enum_check("status", ["pending", "confirmed", "superseded"]),
        Index("ix_pending_actions_lookup", "plan_id", "user_id", "kind", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)        # exactly what was proposed; a changed detail needs a new "yes"
    summary: Mapped[str] = mapped_column(Text, nullable=False)         # what the person was shown
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    created_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(TS)


TRIGGER_KINDS = ["all_responded", "vote_tie", "vote_winner", "pending_too_long", "start_approaching", "weather_risk"]


class AgentTrigger(Base):
    """A plan event the agent spoke up about unprompted (app/agents/triggers.py). The unique key makes each
    (plan, rule, state) fire at most once; the rows also give the per-plan cap and cooldown."""

    __tablename__ = "agent_triggers"
    __table_args__ = (
        enum_check("kind", TRIGGER_KINDS),
        UniqueConstraint("plan_id", "kind", "fingerprint", name="uq_agent_triggers_plan_kind_fingerprint"),
        Index("ix_agent_triggers_plan_fired", "plan_id", "fired_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)   # the state it fired on (e.g. the winning option)
    fired_at: Mapped[datetime] = mapped_column(TS, nullable=False)   # from clock.utc_now(), so demos can fast-forward
    message_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("messages.id", ondelete="SET NULL"))


class EventRegistration(Base):
    """Luma events: registration status per participant (link-only)."""

    __tablename__ = "event_registrations"
    __table_args__ = (
        enum_check(
            "status", ["not_registered", "registered", "waitlisted", "approval_pending", "rejected"]
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_participants.id", ondelete="CASCADE"), primary_key=True
    )
    option_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_options.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'not_registered'"))
    updated_at: Mapped[datetime] = updated_at()


class PlanSummary(Base):
    """Rolling summary of older plan messages (keeps agent context small)."""

    __tablename__ = "plan_summaries"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    covers_until_msg_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    updated_at: Mapped[datetime] = updated_at()


class PlanRecap(Base):
    """The funny card SeatAll shares for an outing: a two-line caption and one cartoon picture, one per plan (a second request
    returns the first, so it is made and paid for once). A preview for a booked plan still to come, a recap after the day; the recap
    replaces a preview. The picture is stored here as bytes, a few hundred KB."""

    __tablename__ = "plan_recaps"
    __table_args__ = (
        CheckConstraint("char_length(caption) BETWEEN 1 AND 300", name="caption_length"),
        CheckConstraint("octet_length(image) BETWEEN 1 AND 3145728", name="image_size"),
        enum_check("kind", ["preview", "recap"]),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'recap'"))   # preview: booked, still to come; recap: after
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    image: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    image_mime: Mapped[str] = mapped_column(Text, nullable=False)
    image_model: Mapped[str] = mapped_column(Text, nullable=False)       # which model drew it
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at()


class PlanRecapVideo(Base):
    """The short clip made from a card's picture (Veo), one per card. Made in two steps so it works where nothing may run after a
    reply: asking starts a Veo job and keeps its name (`operation`, status 'making'); each status check asks Veo whether it is done and
    keeps the clip (status 'ready') or the reason it failed. Replaced cards lose their clip. The clip is stored as bytes, a few MB."""

    __tablename__ = "plan_recap_videos"
    __table_args__ = (
        enum_check("status", ["making", "ready", "failed"]),
        CheckConstraint("(status = 'ready') = (video IS NOT NULL)", name="ready_has_video"),
        CheckConstraint("video IS NULL OR octet_length(video) <= 10485760", name="video_size"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    recap_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plan_recaps.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'making'"))
    operation: Mapped[str | None] = mapped_column(Text)                  # Veo's name for the running job
    video: Mapped[bytes | None] = mapped_column(LargeBinary)
    video_mime: Mapped[str | None] = mapped_column(Text)
    video_model: Mapped[str] = mapped_column(Text, nullable=False)
    seconds: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)                      # a short reason when it failed
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at()
    finished_at: Mapped[datetime | None] = mapped_column(TS)


class PlanRecapCandidate(Base):
    """The pictures drawn when someone asks to compare the ways of drawing the friends (neutral, original): up to one per way per plan,
    kept until one is picked (it becomes the plan's card and these are deleted) or a new comparison replaces them. They live here, not in
    the browser, so the server never stores a picture a client sent."""

    __tablename__ = "plan_recap_candidates"
    __table_args__ = (
        enum_check("characters", ["neutral", "original"]),
        enum_check("kind", ["preview", "recap"]),
        CheckConstraint("char_length(caption) BETWEEN 1 AND 300", name="caption_length"),
        CheckConstraint("octet_length(image) BETWEEN 1 AND 3145728", name="image_size"),
        UniqueConstraint("plan_id", "characters"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, index=True)
    characters: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    image: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    image_mime: Mapped[str] = mapped_column(Text, nullable=False)
    image_model: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at()


__all__ = [
    "Plan", "PlanParticipant", "PlanSuggestion", "AvailabilitySlot", "PlanOption", "PlanVote",
    "Booking", "PendingAction", "EventRegistration", "PlanSummary", "PlanRecap", "PlanRecapVideo", "PlanRecapCandidate", "PLAN_STATUSES", "REJECTION_REASONS",
]
