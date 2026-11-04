"""Drop the per-user Muse webhook tokens: one Muse account now sends everything, with one secret (MUSE_WEBHOOK_TOKEN).

Revision ID: 0009
Revises: 0008
The secret lives in apps/events/.env locally and in Secret Manager in prod, so the table has nothing left to hold.
The downgrade brings back the empty table (the old tokens are not restored).
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

UPGRADE = "DROP TABLE IF EXISTS events.muse_tokens;"

DOWNGRADE = """
CREATE TABLE events.muse_tokens (
    user_ref    text PRIMARY KEY,
    token_hash  text NOT NULL UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_muse_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$')
);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
