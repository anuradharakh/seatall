"""Booking service schema: venues, slots, holds, reservations, charges, events.

Revision ID: 0001
Revises:
See docs/BOOKING_SERVICE_DATA_MODEL.md for what each table and constraint is for.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

PRICE_LEVELS = (
    "'PRICE_LEVEL_FREE','PRICE_LEVEL_INEXPENSIVE','PRICE_LEVEL_MODERATE',"
    "'PRICE_LEVEL_EXPENSIVE','PRICE_LEVEL_VERY_EXPENSIVE'"
)

UPGRADE = f"""
CREATE TABLE booking.venues (
    venue_id                text PRIMARY KEY,
    google_place_id         text NOT NULL UNIQUE,
    name                    text NOT NULL,
    address                 text NOT NULL,
    timezone                text NOT NULL DEFAULT 'America/Chicago',
    price_level             text,
    min_party_size          smallint NOT NULL DEFAULT 1,
    max_party_size          smallint NOT NULL DEFAULT 8,
    booking_enabled         boolean NOT NULL DEFAULT true,
    slot_minutes            smallint NOT NULL DEFAULT 90,
    cancellation_fee_cents  integer,
    free_cancellation_hours integer,
    currency                char(3) NOT NULL DEFAULT 'USD',
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_venues_price_level CHECK (price_level IN ({PRICE_LEVELS})),
    CONSTRAINT ck_venues_min_party CHECK (min_party_size >= 1),
    CONSTRAINT ck_venues_max_party CHECK (max_party_size >= min_party_size),
    CONSTRAINT ck_venues_slot_minutes CHECK (slot_minutes > 0),
    CONSTRAINT ck_venues_fee CHECK (cancellation_fee_cents >= 0),
    CONSTRAINT ck_venues_free_hours CHECK (free_cancellation_hours >= 0),
    CONSTRAINT ck_venues_policy_pair CHECK ((cancellation_fee_cents IS NULL) = (free_cancellation_hours IS NULL))
);

CREATE TABLE booking.slot_templates (
    venue_id     text NOT NULL REFERENCES booking.venues ON DELETE CASCADE,
    local_start  time NOT NULL,
    seating_type text NOT NULL,
    capacity     smallint NOT NULL,
    PRIMARY KEY (venue_id, local_start),
    CONSTRAINT ck_slot_templates_seating CHECK (seating_type IN ('standard','counter','bar')),
    CONSTRAINT ck_slot_templates_capacity CHECK (capacity > 0)
);

CREATE TABLE booking.slots (
    slot_id            text PRIMARY KEY,
    venue_id           text NOT NULL REFERENCES booking.venues,
    starts_at          timestamptz NOT NULL,
    ends_at            timestamptz NOT NULL,
    seating_type       text NOT NULL,
    total_capacity     smallint NOT NULL,
    remaining_capacity smallint NOT NULL,
    status             text NOT NULL DEFAULT 'open',
    CONSTRAINT uq_slots_venue_start UNIQUE (venue_id, starts_at),
    CONSTRAINT ck_slots_times CHECK (ends_at > starts_at),
    CONSTRAINT ck_slots_seating CHECK (seating_type IN ('standard','counter','bar')),
    CONSTRAINT ck_slots_total CHECK (total_capacity > 0),
    CONSTRAINT ck_slots_remaining CHECK (remaining_capacity >= 0 AND remaining_capacity <= total_capacity),
    CONSTRAINT ck_slots_status CHECK (status IN ('open','closed'))
);

CREATE TABLE booking.holds (
    hold_id     text PRIMARY KEY,
    hold_token  text NOT NULL UNIQUE,
    slot_id     text NOT NULL REFERENCES booking.slots,
    user_ref    text NOT NULL,
    party_size  smallint NOT NULL,
    status      text NOT NULL DEFAULT 'held',
    expires_at  timestamptz NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    CONSTRAINT ck_holds_party CHECK (party_size > 0),
    CONSTRAINT ck_holds_status CHECK (status IN ('held','confirmed','expired','released'))
);
CREATE INDEX ix_holds_expiry ON booking.holds (expires_at) WHERE status = 'held';

CREATE TABLE booking.reservations (
    reservation_id          text PRIMARY KEY,
    confirmation_code       text NOT NULL UNIQUE,
    hold_id                 text NOT NULL UNIQUE REFERENCES booking.holds,
    slot_id                 text NOT NULL REFERENCES booking.slots,
    user_ref                text NOT NULL,
    guest_name              text NOT NULL,
    guest_email             text NOT NULL,
    guest_phone             text,
    party_size              smallint NOT NULL,
    special_requests        text,
    status                  text NOT NULL DEFAULT 'confirmed',
    cancellation_fee_cents  integer,
    free_cancellation_hours integer,
    free_cancellation_until timestamptz,
    cancelled_at            timestamptz,
    cancelled_by            text,
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_reservations_party CHECK (party_size > 0),
    CONSTRAINT ck_reservations_requests CHECK (char_length(special_requests) <= 500),
    CONSTRAINT ck_reservations_status CHECK (status IN ('confirmed','cancelled')),
    CONSTRAINT ck_reservations_fee CHECK (cancellation_fee_cents >= 0),
    CONSTRAINT ck_reservations_free_hours CHECK (free_cancellation_hours >= 0),
    CONSTRAINT ck_reservations_cancelled_by CHECK (cancelled_by IN ('guest','venue')),
    CONSTRAINT ck_reservations_cancelled CHECK (
        (status = 'confirmed' AND cancelled_at IS NULL AND cancelled_by IS NULL)
        OR (status = 'cancelled' AND cancelled_at IS NOT NULL AND cancelled_by IS NOT NULL)
    )
);
CREATE INDEX ix_reservations_user ON booking.reservations (user_ref, status);

CREATE TABLE booking.charges (
    charge_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    reservation_id text NOT NULL REFERENCES booking.reservations,
    kind           text NOT NULL,
    amount_cents   integer NOT NULL,
    currency       char(3) NOT NULL DEFAULT 'USD',
    status         text NOT NULL DEFAULT 'recorded',
    created_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_charges_reservation_kind UNIQUE (reservation_id, kind),
    CONSTRAINT ck_charges_kind CHECK (kind IN ('late_cancellation_fee','deposit')),
    CONSTRAINT ck_charges_amount CHECK (amount_cents > 0),
    CONSTRAINT ck_charges_status CHECK (status IN ('recorded','waived'))
);

CREATE TABLE booking.idempotency_records (
    scope       text NOT NULL,
    key         text NOT NULL,
    fingerprint text NOT NULL,
    resource_id text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, key),
    CONSTRAINT ck_idempotency_scope CHECK (scope IN ('hold','reservation'))
);

CREATE TABLE booking.reservation_events (
    event_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id text NOT NULL REFERENCES booking.reservations,
    type           text NOT NULL,
    actor          text NOT NULL,
    data           jsonb,
    created_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_events_type CHECK (type IN ('confirmed','cancelled')),
    CONSTRAINT ck_events_actor CHECK (actor IN ('guest','venue','system'))
);
CREATE INDEX ix_events_reservation ON booking.reservation_events (reservation_id, event_id);
"""

TABLES_NEWEST_FIRST = (
    "reservation_events", "idempotency_records", "charges", "reservations",
    "holds", "slots", "slot_templates", "venues",
)


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    for table in TABLES_NEWEST_FIRST:
        op.execute(f"DROP TABLE IF EXISTS booking.{table}")
