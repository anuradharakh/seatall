"""Read-only access for the main app: SELECT on seatall_events for the role `events_reader`, nothing else.

Revision ID: 0007
Revises: 0006
The role itself is created by scripts.setup_database (it needs an admin connection). The grant is skipped, with a notice, if the
role does not exist, so a database set up without it still migrates. The source tables, the delivery log and the run log stay
private to the events service.
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

UPGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'events_reader') THEN
        GRANT SELECT ON events.seatall_events TO events_reader;
    ELSE
        RAISE NOTICE 'role events_reader does not exist: run scripts.setup_database, then migrate again';
    END IF;
END $$;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'events_reader') THEN
        REVOKE ALL ON events.seatall_events FROM events_reader;
    END IF;
END $$;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
