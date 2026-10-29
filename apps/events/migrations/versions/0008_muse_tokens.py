"""Muse webhook tokens in the database, stored as hashes (they used to be plaintext in a local file).

Revision ID: 0008
Revises: 0007
A token is shown once, when it is issued; only its SHA-256 is kept, so a database leak does not leak working webhook URLs,
and tokens survive restarts and new instances (Cloud Run's disk does not).
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE events.muse_tokens (
    user_ref    text PRIMARY KEY,
    token_hash  text NOT NULL UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_muse_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$')
);
"""

DOWNGRADE = "DROP TABLE IF EXISTS events.muse_tokens;"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
