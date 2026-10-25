"""Luma events schema: the events found by scripts/sync.py, and one row per sync run.

Revision ID: 0001
Revises:
See DATA_MODEL.md (in apps/luma_events) for what each table and column is for.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE luma.sync_runs (
    run_id        bigserial PRIMARY KEY,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    city          text NOT NULL,
    window_start  timestamptz NOT NULL,
    window_end    timestamptz NOT NULL,
    queries       text[] NOT NULL,
    calls         integer NOT NULL DEFAULT 0,
    failed_calls  integer NOT NULL DEFAULT 0,
    events_seen   integer NOT NULL DEFAULT 0,
    events_new    integer NOT NULL DEFAULT 0,
    status        text NOT NULL DEFAULT 'running',
    error         text,
    CONSTRAINT ck_sync_runs_status CHECK (status IN ('running', 'ok', 'partial', 'failed')),
    CONSTRAINT ck_sync_runs_window CHECK (window_end > window_start)
);

CREATE TABLE luma.events (
    event_id           text PRIMARY KEY,
    title              text NOT NULL,
    url                text NOT NULL,
    cover_url          text,
    start_at           timestamptz NOT NULL,
    end_at             timestamptz,
    timezone           text,
    location_type      text,
    venue_name         text,
    address            text,
    address_hidden     boolean NOT NULL DEFAULT false,
    neighborhood       text,
    city               text,
    region             text,
    lat                double precision,
    lng                double precision,
    google_place_id    text,
    hosts              text[] NOT NULL DEFAULT '{}',
    guest_count        integer,
    is_free            boolean,
    price_cents        integer,
    currency           text,
    price_text         text,
    sold_out           boolean,
    spots_remaining    integer,
    approval_required  boolean,
    queries            text[] NOT NULL DEFAULT '{}',
    raw                jsonb NOT NULL,
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    last_run_id        bigint REFERENCES luma.sync_runs ON DELETE SET NULL,
    CONSTRAINT ck_events_hidden_address CHECK (
        NOT address_hidden OR (address IS NULL AND lat IS NULL AND lng IS NULL)
    )
);

CREATE INDEX ix_events_start_at ON luma.events (start_at);
CREATE INDEX ix_events_city_start_at ON luma.events (city, start_at);
CREATE INDEX ix_events_google_place_id ON luma.events (google_place_id) WHERE google_place_id IS NOT NULL;
CREATE INDEX ix_events_queries ON luma.events USING gin (queries);
"""

DOWNGRADE = """
DROP TABLE IF EXISTS luma.events;
DROP TABLE IF EXISTS luma.sync_runs;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
