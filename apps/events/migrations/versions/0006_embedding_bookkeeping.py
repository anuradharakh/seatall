"""Embedding bookkeeping on seatall_events: which model made the vector, from which text, and when.

Revision ID: 0006
Revises: 0005
A vector is only comparable with vectors from the same model, so the model id is stored with it (as the moonshot mood board
does). The text hash tells the filler which events changed since they were embedded.
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE events.seatall_events
    ADD COLUMN embedding_model text,
    ADD COLUMN embedding_hash  text,
    ADD COLUMN embedded_at     timestamptz,
    ADD CONSTRAINT ck_seatall_events_embedding_meta CHECK (
        (embedding IS NULL AND embedding_model IS NULL AND embedding_hash IS NULL AND embedded_at IS NULL)
        OR (embedding IS NOT NULL AND embedding_model IS NOT NULL AND embedding_hash IS NOT NULL AND embedded_at IS NOT NULL)
    );
"""

DOWNGRADE = """
ALTER TABLE events.seatall_events
    DROP CONSTRAINT ck_seatall_events_embedding_meta,
    DROP COLUMN embedded_at, DROP COLUMN embedding_hash, DROP COLUMN embedding_model;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
