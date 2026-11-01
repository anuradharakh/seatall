"""One request, one tool: a search or a table check with an area, a day and a time saves them on a plan that has
none yet (found by the scenario runner: "find us somewhere downtown" set the area and stopped; "dinner Friday at
8" searched and never saved the time). Never overwrites; the time only for the organizer. No LLM.

Run with local Postgres up:  make test-db
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.agents import tools
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid

ANU, BESTE = str(sid("user", "anu")), str(sid("user", "beste"))
DAY = (date.today() + timedelta(days=6)).isoformat()
PLACES = [{"place_id": f"adopt-{i}", "name": n, "address": f"{i} W Lake St, Chicago", "rating": 4.8 - i / 10,
           "price_level": "PRICE_LEVEL_MODERATE"} for i, n in enumerate(["Adopt Alpha", "Adopt Beta"], 1)]


@pytest.fixture
def places(monkeypatch):
    monkeypatch.setattr(tools._places, "search_restaurants", lambda **kw: [dict(p) for p in PLACES])


def cfg(chat, user=ANU, said="find us somewhere downtown Friday at 8pm"):
    return {"configurable": {"user_id": user, "thread_id": chat, "chat_id": chat, "run": {"user_message": said}}}


def plan_facts(chat):
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == chat))
        start = p.start_at.astimezone(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M") if p.start_at else None
        return p.area_preference, start


def test_the_organizers_scout_saves_the_area_and_the_time(seeded, provider, places):
    chat = "adopt-1"
    record_participants(chat, ANU, None, [ANU, BESTE])
    out = tools.scout_venues.func(area="downtown", date=DAY, time_of_day="8pm", party_size=2, config=cfg(chat))
    assert out["saved_on_plan"] == {"area": "downtown", "time": out["saved_on_plan"]["time"]}
    assert plan_facts(chat) == ("downtown", f"{DAY} 20:00")


def test_a_plan_keeps_its_time_and_an_area_nobody_named(seeded, provider, places):
    chat = "adopt-2"
    record_participants(chat, ANU, None, [ANU, BESTE])
    tools.scout_venues.func(area="West Loop", date=DAY, time_of_day="18:30", party_size=2,
                            config=cfg(chat, said="dinner in the west loop at 6:30pm"))
    again = tools.scout_venues.func(area="River North", date=DAY, time_of_day="21:30", party_size=2,
                                    config=cfg(chat, said="any other places? 9:30pm"))   # the model's area, not theirs
    assert "saved_on_plan" not in again and plan_facts(chat) == ("West Loop", f"{DAY} 18:30")


def test_an_area_the_person_names_replaces_the_plans(seeded, provider, places):
    # set_plan_area is no longer an agent tool: "find us somewhere downtown" on a West Loop plan is one scout call,
    # which finds places there and moves the plan's area (the agent used to save the area and stop)
    chat = "adopt-2b"
    record_participants(chat, ANU, None, [ANU, BESTE])
    tools.scout_venues.func(area="West Loop", date=DAY, time_of_day="18:30", party_size=2,
                            config=cfg(chat, said="dinner in the west loop at 6:30pm"))
    moved = tools.scout_venues.func(area="downtown", party_size=2, config=cfg(chat, said="@SeatAll find us somewhere downtown"))
    assert moved["saved_on_plan"] == {"area": "downtown"} and plan_facts(chat) == ("downtown", f"{DAY} 18:30")


def test_someone_else_can_set_the_area_but_not_the_time(seeded, provider, places):
    chat = "adopt-3"
    record_participants(chat, ANU, None, [ANU, BESTE])
    out = tools.scout_venues.func(area="South Loop", date=DAY, time_of_day="20:00", party_size=2, config=cfg(chat, BESTE))
    assert out["saved_on_plan"] == {"area": "South Loop"} and plan_facts(chat) == ("South Loop", None)


def test_a_search_saves_the_area_but_a_named_lookup_does_not(seeded, places):
    chat = "adopt-4"
    record_participants(chat, ANU, None, [ANU, BESTE])
    named = tools.search_places.func(name="Adopt Alpha", area="Gold Coast", config=cfg(chat))
    assert "saved_on_plan" not in named and plan_facts(chat)[0] is None
    out = tools.search_places.func(area="Wicker Park", config=cfg(chat))
    assert out["saved_on_plan"] == {"area": "Wicker Park"} and plan_facts(chat)[0] == "Wicker Park"


def test_without_a_day_and_time_nothing_about_time_is_saved(seeded, provider, places):
    chat = "adopt-5"
    record_participants(chat, ANU, None, [ANU, BESTE])
    out = tools.scout_venues.func(party_size=2, config=cfg(chat))
    assert "saved_on_plan" not in out and plan_facts(chat) == (None, None)


def test_a_search_never_saves_a_time_nobody_said(seeded, provider, places):
    chat = "adopt-6"
    record_participants(chat, ANU, None, [ANU, BESTE])
    out = tools.scout_venues.func(date=DAY, time_of_day="19:00", party_size=2, config=cfg(chat, said="find us somewhere"))
    assert "saved_on_plan" not in out and plan_facts(chat) == (None, None)
