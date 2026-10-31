"""event options: a plan option can be an event from the events list (source 'events').

Revision ID: 0010_event_options
Revises: 0009_moods
Create Date: 2026-10-31

When a group picks an event from search_events it becomes a plan option, so people can vote and RSVP like for a place.
`external_id` is the event's id in events.seatall_events and the snapshot holds what to show (title, when, venue, price,
link). Events are not booked here: the card shows Get tickets. Nothing existing changes.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0010_event_options"
down_revision: Union[str, None] = "0009_moods"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT = "ck_plan_options_source_valid"          # op.f: already the full name, the naming convention must not add its prefix again


def upgrade() -> None:
    op.drop_constraint(op.f(CONSTRAINT), "plan_options", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT), "plan_options", "source IN ('google_places', 'luma', 'events')")


def downgrade() -> None:
    op.execute("DELETE FROM plan_options WHERE source = 'events'")        # their votes go with them (cascade)
    op.drop_constraint(op.f(CONSTRAINT), "plan_options", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT), "plan_options", "source IN ('google_places', 'luma')")
