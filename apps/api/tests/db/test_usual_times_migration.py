"""Migration 0011 turns weekday_/weekend_ usual times into per-day values, and back (UX v2 / B-V3).

Run with local Postgres up:  make test-db
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from scripts.seed import sid
from tests.db.conftest import API_DIR

MINHAE = str(sid("user", "minhae"))


def _cfg():
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    return cfg


def times(eng):
    with eng.connect() as c:
        return c.execute(text("SELECT preferred_times FROM user_preferences WHERE user_id = :u"), {"u": MINHAE}).scalar()


def test_old_answers_become_their_days_and_fold_back(seeded):
    eng = seeded[0]
    command.downgrade(_cfg(), "0010_event_options")
    with eng.begin() as c:
        c.execute(text("UPDATE user_preferences SET preferred_times = ARRAY['weekend_morning', 'weekday_evening'] WHERE user_id = :u"),
                  {"u": MINHAE})
    command.upgrade(_cfg(), "head")
    assert times(eng) == ["saturday_morning", "sunday_morning", "monday_evening", "tuesday_evening", "wednesday_evening",
                          "thursday_evening", "friday_evening"]

    with eng.begin() as c:                      # a single day after the upgrade
        c.execute(text("UPDATE user_preferences SET preferred_times = ARRAY['wednesday_evening'] WHERE user_id = :u"), {"u": MINHAE})
    command.downgrade(_cfg(), "0010_event_options")
    assert times(eng) == ["weekday_evening"]    # folded back (widened to every weekday evening)
    command.upgrade(_cfg(), "head")


def test_only_per_day_values_are_allowed_now(seeded):
    import pytest
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):
        with seeded[0].begin() as c:
            c.execute(text("UPDATE user_preferences SET preferred_times = ARRAY['weekday_evening'] WHERE user_id = :u"), {"u": MINHAE})
