"""Category `social`: get-togethers (meetups, trivia and game nights, run clubs, block parties, mixers).

Revision ID: 0005
Revises: 0004
The compiled table's category check gains `social`. Downgrading moves social events to `festival_celebration`.
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

OLD = "'food_drink','music','comedy_theatre','festival_celebration','arts_culture','family','sports','other'"
NEW = "'food_drink','music','comedy_theatre','festival_celebration','arts_culture','family','sports','social','other'"


def _check(values: str) -> str:
    return ("ALTER TABLE events.seatall_events DROP CONSTRAINT ck_events_category; "
            f"ALTER TABLE events.seatall_events ADD CONSTRAINT ck_events_category CHECK (category IN ({values}));")


def upgrade() -> None:
    op.execute(_check(NEW))


def downgrade() -> None:
    op.execute("UPDATE events.seatall_events SET category = 'festival_celebration' WHERE category = 'social';" + _check(OLD))
