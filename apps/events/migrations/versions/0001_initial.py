"""Events schema: events, event_sources, ingest_runs.

Revision ID: 0001
Revises:
Later migrations renamed and reshaped these tables; the current schema is in docs/events/DESIGN.md section 4.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

CATEGORIES = ("'food_drink','music','comedy_theatre','festival_celebration','arts_culture','family','sports','other'")
SOURCES = "'grok','seatgeek','choose_chicago'"

UPGRADE = f"""
CREATE TABLE events.events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dedupe_key      text NOT NULL UNIQUE,
    title           text NOT NULL,
    category        text NOT NULL,
    start_at        timestamptz NOT NULL,
    end_at          timestamptz,
    all_day         boolean NOT NULL DEFAULT false,
    timezone        text NOT NULL DEFAULT 'America/Chicago',
    venue_name      text,
    address         text,
    neighborhood    text,
    lat             double precision,
    lng             double precision,
    price_text      text,
    price_min_cents integer,
    is_free         boolean,
    url             text NOT NULL,
    image_url       text,
    summary         text,
    confidence      text NOT NULL,
    status          text NOT NULL DEFAULT 'active',
    series_key      text,
    embedding       public.vector(768),
    search_text     tsvector GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(title, '') || ' ' || coalesce(venue_name, '') || ' ' || coalesce(summary, ''))
    ) STORED,
    first_seen      timestamptz NOT NULL DEFAULT now(),
    last_seen       timestamptz NOT NULL DEFAULT now(),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_events_title CHECK (char_length(title) BETWEEN 1 AND 200),
    CONSTRAINT ck_events_category CHECK (category IN ({CATEGORIES})),
    CONSTRAINT ck_events_end_after_start CHECK (end_at IS NULL OR end_at >= start_at),
    CONSTRAINT ck_events_lat CHECK (lat IS NULL OR lat BETWEEN -90 AND 90),
    CONSTRAINT ck_events_lng CHECK (lng IS NULL OR lng BETWEEN -180 AND 180),
    CONSTRAINT ck_events_lat_lng_pair CHECK ((lat IS NULL) = (lng IS NULL)),
    CONSTRAINT ck_events_price_nonneg CHECK (price_min_cents IS NULL OR price_min_cents >= 0),
    CONSTRAINT ck_events_url_https CHECK (url LIKE 'https://%'),
    CONSTRAINT ck_events_image_https CHECK (image_url IS NULL OR image_url LIKE 'https://%'),
    CONSTRAINT ck_events_summary_len CHECK (summary IS NULL OR char_length(summary) <= 280),
    CONSTRAINT ck_events_confidence CHECK (confidence IN ('official','corroborated','unconfirmed')),
    CONSTRAINT ck_events_status CHECK (status IN ('active','cancelled','past'))
);
CREATE INDEX ix_events_start_at ON events.events (start_at);
CREATE INDEX ix_events_category ON events.events (category);
CREATE INDEX ix_events_status ON events.events (status);
CREATE INDEX ix_events_lat_lng ON events.events (lat, lng);
CREATE INDEX ix_events_search_text ON events.events USING gin (search_text);
CREATE INDEX ix_events_embedding ON events.events USING hnsw (embedding public.vector_cosine_ops);

CREATE TABLE events.event_sources (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id    uuid NOT NULL REFERENCES events.events ON DELETE CASCADE,
    source      text NOT NULL,
    source_id   text NOT NULL,
    source_url  text,
    raw         jsonb NOT NULL,
    fetched_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_event_sources_source CHECK (source IN ({SOURCES})),
    CONSTRAINT ck_event_sources_url_https CHECK (source_url IS NULL OR source_url LIKE 'https://%'),
    CONSTRAINT uq_event_sources_source_id UNIQUE (source, source_id)
);
CREATE INDEX ix_event_sources_event ON events.event_sources (event_id);

CREATE TABLE events.ingest_runs (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source              text NOT NULL,
    window_start        date,
    window_end          date,
    started_at          timestamptz NOT NULL DEFAULT now(),
    finished_at         timestamptz,
    fetched             integer NOT NULL DEFAULT 0,
    inserted            integer NOT NULL DEFAULT 0,
    updated             integer NOT NULL DEFAULT 0,
    skipped             integer NOT NULL DEFAULT 0,
    estimated_cost_usd  numeric(10, 4),
    error               text,
    CONSTRAINT ck_ingest_runs_source CHECK (source IN ({SOURCES})),
    CONSTRAINT ck_ingest_runs_counts CHECK (fetched >= 0 AND inserted >= 0 AND updated >= 0 AND skipped >= 0),
    CONSTRAINT ck_ingest_runs_window CHECK (window_end IS NULL OR window_start IS NULL OR window_end >= window_start)
);
CREATE INDEX ix_ingest_runs_source_started ON events.ingest_runs (source, started_at DESC);
"""

DOWNGRADE = """
DROP TABLE IF EXISTS events.ingest_runs;
DROP TABLE IF EXISTS events.event_sources;
DROP TABLE IF EXISTS events.events;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
