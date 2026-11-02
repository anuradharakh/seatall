"""user_preferences.preferred_times: one value per day and part of day.

Revision ID: 0011_usual_times_per_day
Revises: 0010_event_options
Create Date: 2026-11-01

UX v2 B-V3 (decided 2026-11-01): the onboarding grid is 7 days x morning / afternoon / evening, so usual times are
stored per day ("monday_morning" ... "sunday_evening", 21 values) instead of weekday_ / weekend_ (6 values). Existing
answers are converted, never dropped: weekday_X becomes monday_X ... friday_X, weekend_X becomes saturday_X and
sunday_X. Downgrade folds them back (any weekday ticked -> weekday_X), which can widen a single day to all of them.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0011_usual_times_per_day"
down_revision: Union[str, None] = "0010_event_options"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PARTS = ("morning", "afternoon", "evening")
NEW = [f"{d}_{p}" for d in DAYS for p in PARTS]
OLD = [f"{k}_{p}" for k in ("weekday", "weekend") for p in PARTS]
CK = "ck_user_preferences_preferred_times_values_valid"


def _check(values) -> str:
    return "preferred_times IS NULL OR preferred_times <@ ARRAY[" + ", ".join(f"'{v}'" for v in values) + "]::text[]"


def _expand(values: list[str]) -> list[str]:
    out = []
    for v in values:
        kind, _, part = v.partition("_")
        days = DAYS[:5] if kind == "weekday" else DAYS[5:] if kind == "weekend" else (kind,)
        out += [f"{d}_{part}" for d in days if f"{d}_{part}" not in out]
    return out


def _fold(values: list[str]) -> list[str]:
    out = []
    for v in values:
        day, _, part = v.partition("_")
        old = f"{'weekend' if day in DAYS[5:] else 'weekday'}_{part}"
        if old not in out:
            out.append(old)
    return out


def _convert(fn, new_values) -> None:
    conn = op.get_bind()
    op.drop_constraint(op.f(CK), "user_preferences", type_="check")
    for uid, times in conn.execute(sa.text("SELECT user_id, preferred_times FROM user_preferences WHERE preferred_times IS NOT NULL")):
        conn.execute(sa.text("UPDATE user_preferences SET preferred_times = :t WHERE user_id = :u"), {"t": fn(list(times)), "u": uid})
    op.create_check_constraint(op.f(CK), "user_preferences", _check(new_values))


def upgrade() -> None:
    _convert(_expand, NEW)


def downgrade() -> None:
    _convert(_fold, OLD)
