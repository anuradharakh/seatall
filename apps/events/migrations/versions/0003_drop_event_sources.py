"""The compiled table now carries its sources; the old event_sources table goes.

Revision ID: 0003
Revises: 0002
Which sources saw an event is `seatall_events.sources` (set by the compile step) and the landing
rows themselves point at the event (`seatall_event_id`). Existing rows are backfilled first.
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = """
UPDATE events.seatall_events e
SET sources = s.sources, source_count = cardinality(s.sources)
FROM (SELECT event_id, array_agg(DISTINCT source ORDER BY source) AS sources FROM events.event_sources GROUP BY event_id) s
WHERE s.event_id = e.id;
DROP TABLE events.event_sources;
"""

DOWNGRADE = """
CREATE TABLE events.event_sources (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id    uuid NOT NULL REFERENCES events.seatall_events ON DELETE CASCADE,
    source      text NOT NULL,
    source_id   text NOT NULL,
    source_url  text,
    raw         jsonb NOT NULL,
    fetched_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_event_sources_source CHECK (source IN ('grok','seatgeek','choose_chicago','luma','muse')),
    CONSTRAINT ck_event_sources_url_https CHECK (source_url IS NULL OR source_url LIKE 'https://%'),
    CONSTRAINT uq_event_sources_source_id UNIQUE (source, source_id)
);
CREATE INDEX ix_event_sources_event ON events.event_sources (event_id);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
