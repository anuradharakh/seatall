"""agent_triggers: allow the weather_risk nudge.

Revision ID: 0007_weather_trigger
Revises: 0006_agent_triggers
Create Date: 2026-10-19

S24e adds one nudge kind: about a day before a booked or ready-to-book plan that is exposed to the weather
(outdoor seating, a rooftop, an outdoor outing), SeatAll warns the group once when the National Weather Service
forecasts rain, wind, cold or heat. Only the CHECK on agent_triggers.kind changes; no data changes.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0007_weather_trigger"
down_revision: Union[str, None] = "0006_agent_triggers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BEFORE = ("all_responded", "vote_tie", "vote_winner", "pending_too_long", "start_approaching")
AFTER = BEFORE + ("weather_risk",)


def _check(kinds) -> str:
    return "kind IN (" + ", ".join(f"'{k}'" for k in kinds) + ")"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_agent_triggers_kind"), "agent_triggers", type_="check")
    op.create_check_constraint(op.f("ck_agent_triggers_kind"), "agent_triggers", _check(AFTER))


def downgrade() -> None:
    op.execute("DELETE FROM agent_triggers WHERE kind = 'weather_risk'")
    op.drop_constraint(op.f("ck_agent_triggers_kind"), "agent_triggers", type_="check")
    op.create_check_constraint(op.f("ck_agent_triggers_kind"), "agent_triggers", _check(BEFORE))
