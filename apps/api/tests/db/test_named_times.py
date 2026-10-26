"""A named time ("lunch", "afternoon") is enough, and a reply that lists other venues brings the vote card."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.agents.tools import _when, rank_venues, set_plan_time, suggest_change
from app.chat.agent_runner import _plan_options_card
from app.db.models import Plan, PlanSuggestion
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid
from tests.db.confirm import confirm_flow

ANU, MINHAE = str(sid("user", "anu")), str(sid("user", "minhae"))
CHAT = "named-times-chat"
CHICAGO = ZoneInfo("America/Chicago")
# The plan's day: a Sunday at least a week ahead, so "move it to lunch" is never in the past (a fixed date broke
# the reschedule test once that day's lunch had gone by)
_today = datetime.now(CHICAGO).date()
SUNDAY = _today + timedelta(days=7 + (6 - _today.weekday()) % 7)
DAY, NEXT_DAY = SUNDAY.isoformat(), (SUNDAY + timedelta(days=1)).isoformat()
VENUES = [{"place_id": f"nt-{i}", "name": n, "address": f"{i} Main St", "rating": 4.5, "price_level": "PRICE_LEVEL_MODERATE"}
          for i, n in enumerate(["Basil Leaf Cafe", "Monteverde", "Formento's", "RPM Italian"], 1)]


@pytest.fixture(scope="module")
def plan(seeded):
    record_participants(CHAT, ANU, None, [ANU, MINHAE])
    cfg = {"configurable": {"user_id": ANU, "thread_id": CHAT}}
    rank_venues.func(venues=VENUES, config=cfg)
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        p.start_at = datetime(SUNDAY.year, SUNDAY.month, SUNDAY.day, 18, 30, tzinfo=CHICAGO)   # a Sunday dinner
        return str(p.id)


def cfg(user, said="can we do lunch instead?"):
    return {"configurable": {"user_id": user, "thread_id": CHAT, "run": {"user_message": said}}}


@pytest.mark.parametrize("said, expected", [
    ("lunch", "12:30"), ("afternoon lunch", "12:30"), ("afternoon", "15:00"), ("brunch", "11:00"),
    ("morning", "09:30"), ("11am", "11:00"), ("7:30pm", "19:30"),
])
def test_named_and_clock_times_resolve_on_the_plans_own_day(plan, said, expected):
    moment = datetime.fromisoformat(_when(None, said, "America/Chicago", plan))
    assert (moment.date().isoformat(), moment.strftime("%H:%M")) == (DAY, expected)


def test_a_different_day_can_still_be_named(plan):
    assert _when(NEXT_DAY, "lunch", "America/Chicago", plan).startswith(f"{NEXT_DAY}T12:30")


def test_without_a_plan_day_or_a_time_it_still_asks():
    from app.persistence.plan_chat import PlanActionError
    with pytest.raises(PlanActionError):
        _when(None, "lunch", "America/Chicago", None)
    with pytest.raises(PlanActionError):
        _when(DAY, "sometime", "America/Chicago", None)


def test_suggesting_afternoon_lunch_records_the_suggestion_without_asking_for_a_time(plan):
    out = suggest_change.func(kind="time", time_of_day="afternoon lunch", config=cfg(MINHAE))
    assert out["done"] is True, out
    with session_scope() as s:
        sug = s.scalars(select(PlanSuggestion).where(PlanSuggestion.plan_id == plan)).all()[-1]
        local = sug.proposed_start_at.astimezone(ZoneInfo("America/Chicago"))
        assert (local.date().isoformat(), local.strftime("%H:%M"), sug.status) == (DAY, "12:30", "open")


def test_the_organizer_can_reschedule_to_lunch_without_a_date(plan):
    first = set_plan_time.func(time_of_day="lunch", config=cfg(ANU))
    assert first["needs_confirmation"] is True and "12:30 PM" in first["confirmation"]["summary"]
    done = confirm_flow(set_plan_time, cfg(ANU), time_of_day="lunch")
    assert done["done"] is True, done
    with session_scope() as s:
        start = s.scalar(select(Plan.start_at).where(Plan.thread_id == CHAT)).astimezone(ZoneInfo("America/Chicago"))
        assert start.strftime("%Y-%m-%d %H:%M") == f"{DAY} 12:30"


def test_a_reply_that_lists_other_venues_brings_the_vote_card(plan):
    card = _plan_options_card(plan, "Let's check Monteverde or Formento's next. Which one?")
    assert card["plan_id"] == plan
    assert [v["name"] for v in card["venues"]][:2] == ["Basil Leaf Cafe", "Monteverde"]
    assert all(v["option_id"] and v["group_match_score"] is not None for v in card["venues"])
    assert _plan_options_card(plan, "Monteverde has no table at 11.") is None      # one venue is not a list
    assert _plan_options_card(plan, "") is None and _plan_options_card(None, "Monteverde Formento's") is None
