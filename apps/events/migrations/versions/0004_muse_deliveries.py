"""Muse deliveries: the log of every POST the Muse webhook received (raw body kept for accepted ones).

Revision ID: 0004
Revises: 0003
Muse's real payload format is not documented, so the raw body of every accepted delivery is kept to read it later.
Rejected deliveries (bad token, empty, too large) are logged without the body.
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE events.muse_deliveries (
    delivery_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    received_at     timestamptz NOT NULL DEFAULT now(),
    user_ref        text,
    outcome         text NOT NULL,
    reason          text,
    format          text,
    content_type    text,
    user_agent      text,
    raw_body        text,
    invalid_events  jsonb NOT NULL DEFAULT '[]'::jsonb,
    event_ids       text[] NOT NULL DEFAULT '{}',
    duplicates      integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_muse_deliveries_outcome CHECK (outcome IN ('accepted', 'rejected')),
    CONSTRAINT ck_muse_deliveries_rejected_no_body CHECK (outcome = 'accepted' OR raw_body IS NULL)
);
CREATE INDEX ix_muse_deliveries_user ON events.muse_deliveries (user_ref, received_at DESC);
"""

DOWNGRADE = "DROP TABLE IF EXISTS events.muse_deliveries;"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
