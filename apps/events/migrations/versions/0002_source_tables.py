"""Source tables and the compiled table: one landing table per source, `seatall_events` for the app.

Revision ID: 0002
Revises: 0001
Each source keeps what it said, in its own fields, plus the raw JSON, so the compiled table can be
rebuilt from them without calling the source again. `seatall_event_id` points from a source row to the
compiled event it became. `events.events` is renamed `seatall_events`.
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SOURCES = "'grok','seatgeek','choose_chicago','luma','muse'"

UPGRADE = f"""
ALTER TABLE events.events RENAME TO seatall_events;
ALTER TABLE events.seatall_events
    ADD COLUMN sources text[] NOT NULL DEFAULT '{{}}',
    ADD COLUMN source_count integer NOT NULL DEFAULT 0,
    ADD CONSTRAINT ck_seatall_events_source_count CHECK (source_count >= 0);

ALTER TABLE events.ingest_runs DROP CONSTRAINT ck_ingest_runs_source;
ALTER TABLE events.ingest_runs
    ADD CONSTRAINT ck_ingest_runs_source CHECK (source IN ({SOURCES})),
    ADD COLUMN calls integer NOT NULL DEFAULT 0,
    ADD COLUMN failed_calls integer NOT NULL DEFAULT 0,
    ADD COLUMN status text NOT NULL DEFAULT 'ok',
    ADD COLUMN details jsonb NOT NULL DEFAULT '{{}}'::jsonb,
    ADD CONSTRAINT ck_ingest_runs_status CHECK (status IN ('running','ok','partial','failed')),
    ADD CONSTRAINT ck_ingest_runs_calls CHECK (calls >= 0 AND failed_calls >= 0);

ALTER TABLE events.event_sources DROP CONSTRAINT ck_event_sources_source;
ALTER TABLE events.event_sources ADD CONSTRAINT ck_event_sources_source CHECK (source IN ({SOURCES}));

CREATE TABLE events.luma_events (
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
    hosts              text[] NOT NULL DEFAULT '{{}}',
    guest_count        integer,
    is_free            boolean,
    price_cents        integer,
    currency           text,
    price_text         text,
    sold_out           boolean,
    spots_remaining    integer,
    approval_required  boolean,
    queries            text[] NOT NULL DEFAULT '{{}}',
    raw                jsonb NOT NULL,
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    run_id             uuid REFERENCES events.ingest_runs ON DELETE SET NULL,
    seatall_event_id   uuid REFERENCES events.seatall_events ON DELETE SET NULL,
    CONSTRAINT ck_luma_events_hidden_address CHECK (
        NOT address_hidden OR (address IS NULL AND lat IS NULL AND lng IS NULL)
    )
);
CREATE INDEX ix_luma_events_start_at ON events.luma_events (start_at);
CREATE INDEX ix_luma_events_city_start_at ON events.luma_events (city, start_at);
CREATE INDEX ix_luma_events_google_place_id ON events.luma_events (google_place_id) WHERE google_place_id IS NOT NULL;
CREATE INDEX ix_luma_events_queries ON events.luma_events USING gin (queries);
CREATE INDEX ix_luma_events_seatall ON events.luma_events (seatall_event_id);

CREATE TABLE events.seatgeek_events (
    event_id           text PRIMARY KEY,
    title              text NOT NULL,
    short_title        text,
    type               text,
    taxonomies         text[] NOT NULL DEFAULT '{{}}',
    status             text,
    start_at           timestamptz NOT NULL,
    time_tbd           boolean NOT NULL DEFAULT false,
    timezone           text,
    url                text NOT NULL,
    image_url          text,
    venue_name         text,
    address            text,
    city               text,
    state              text,
    lat                double precision,
    lng                double precision,
    performers         text[] NOT NULL DEFAULT '{{}}',
    popularity         double precision,
    score              double precision,
    lowest_price       numeric(10, 2),
    average_price      numeric(10, 2),
    highest_price      numeric(10, 2),
    raw                jsonb NOT NULL,
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    run_id             uuid REFERENCES events.ingest_runs ON DELETE SET NULL,
    seatall_event_id   uuid REFERENCES events.seatall_events ON DELETE SET NULL
);
CREATE INDEX ix_seatgeek_events_start_at ON events.seatgeek_events (start_at);
CREATE INDEX ix_seatgeek_events_seatall ON events.seatgeek_events (seatall_event_id);

CREATE TABLE events.chicago_events (
    event_id           text PRIMARY KEY,
    site_id            bigint,
    slug               text,
    title              text NOT NULL,
    start_at           timestamptz NOT NULL,
    end_at             timestamptz,
    all_day            boolean NOT NULL DEFAULT false,
    timezone           text,
    cost_text          text,
    is_free            boolean,
    price_min_cents    integer,
    categories         text[] NOT NULL DEFAULT '{{}}',
    venue_name         text,
    address            text,
    city               text,
    zip                text,
    website            text,
    listing_url        text NOT NULL,
    image_url          text,
    raw                jsonb NOT NULL,
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    run_id             uuid REFERENCES events.ingest_runs ON DELETE SET NULL,
    seatall_event_id   uuid REFERENCES events.seatall_events ON DELETE SET NULL
);
CREATE INDEX ix_chicago_events_start_at ON events.chicago_events (start_at);
CREATE INDEX ix_chicago_events_seatall ON events.chicago_events (seatall_event_id);

CREATE TABLE events.grok_events (
    event_id           text PRIMARY KEY,
    title              text NOT NULL,
    category           text,
    start_at           timestamptz NOT NULL,
    all_day            boolean NOT NULL DEFAULT false,
    venue_name         text,
    neighborhood       text,
    price_text         text,
    is_free            boolean,
    url                text NOT NULL,
    post_url           text,
    poster_handle      text,
    link               text,
    confirmed          boolean,
    cited              boolean NOT NULL DEFAULT false,
    raw                jsonb NOT NULL,
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    run_id             uuid REFERENCES events.ingest_runs ON DELETE SET NULL,
    seatall_event_id   uuid REFERENCES events.seatall_events ON DELETE SET NULL
);
CREATE INDEX ix_grok_events_start_at ON events.grok_events (start_at);
CREATE INDEX ix_grok_events_seatall ON events.grok_events (seatall_event_id);

CREATE TABLE events.muse_events (
    event_id           text PRIMARY KEY,
    delivery_id        text,
    user_ref           text,
    title              text NOT NULL,
    category           text,
    start_at           timestamptz,
    venue_name         text,
    city               text,
    source_platform    text,
    source_url         text,
    raw                jsonb NOT NULL,
    received_at        timestamptz NOT NULL DEFAULT now(),
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    run_id             uuid REFERENCES events.ingest_runs ON DELETE SET NULL,
    seatall_event_id   uuid REFERENCES events.seatall_events ON DELETE SET NULL
);
CREATE INDEX ix_muse_events_start_at ON events.muse_events (start_at);
CREATE INDEX ix_muse_events_user ON events.muse_events (user_ref);
CREATE INDEX ix_muse_events_seatall ON events.muse_events (seatall_event_id);
"""

DOWNGRADE = """
DROP TABLE IF EXISTS events.muse_events;
DROP TABLE IF EXISTS events.grok_events;
DROP TABLE IF EXISTS events.chicago_events;
DROP TABLE IF EXISTS events.seatgeek_events;
DROP TABLE IF EXISTS events.luma_events;

DELETE FROM events.event_sources WHERE source NOT IN ('grok','seatgeek','choose_chicago');
ALTER TABLE events.event_sources DROP CONSTRAINT ck_event_sources_source;
ALTER TABLE events.event_sources ADD CONSTRAINT ck_event_sources_source CHECK (source IN ('grok','seatgeek','choose_chicago'));

DELETE FROM events.ingest_runs WHERE source NOT IN ('grok','seatgeek','choose_chicago');
ALTER TABLE events.ingest_runs
    DROP CONSTRAINT ck_ingest_runs_calls, DROP CONSTRAINT ck_ingest_runs_status, DROP CONSTRAINT ck_ingest_runs_source,
    DROP COLUMN details, DROP COLUMN status, DROP COLUMN failed_calls, DROP COLUMN calls;
ALTER TABLE events.ingest_runs ADD CONSTRAINT ck_ingest_runs_source CHECK (source IN ('grok','seatgeek','choose_chicago'));

ALTER TABLE events.seatall_events DROP CONSTRAINT ck_seatall_events_source_count, DROP COLUMN source_count, DROP COLUMN sources;
ALTER TABLE events.seatall_events RENAME TO events;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
