"""S24d gate: the Venue Scout against the real demo booking service (started by the `provider` fixture), and with
the service down. Google Places is not called: the places are given.

Run with local Postgres up:  make test-db
"""

from datetime import date, timedelta

import pytest

from app.services import time_text, venue_scout as vs
from tests.db.conftest import free_port

PLACES = [{"place_id": f"scout-{i}", "name": n, "address": f"{i} W Randolph St, Chicago", "rating": r,
           "price_level": "PRICE_LEVEL_MODERATE", "serves_brunch": True, "serves_lunch": True}
          for i, (n, r) in enumerate([("Scout Alpha", 4.8), ("Scout Beta", 4.6), ("Scout Gamma", 4.4)], 1)]
DINNER_ONLY = [{**p, "place_id": f"dinner-{p['place_id']}", "serves_brunch": False, "serves_lunch": False}
               for p in PLACES]
WANTED = {"cuisines": [], "dietary": [], "avoid": [], "budget_target": 35}
DAY = (date.today() + timedelta(days=6)).isoformat()


def test_a_dinner_scout_finds_tables_and_never_holds_one(provider):
    import requests
    from tests.db.conftest import SERVICE_KEY
    before = requests.get(provider + "/v1/debug/state", headers={"X-Service-Key": SERVICE_KEY}, timeout=5).json()
    r = vs.scout(PLACES, WANTED, DAY, 4, "18:30")
    assert r.status == "ok" and [v["name"] for v in r.venues] == ["Scout Alpha", "Scout Beta", "Scout Gamma"]
    assert {v["availability_status"] for v in r.venues} == {"open"} and r.checked == 3
    seven = vs.scout(PLACES, WANTED, DAY, 4, "19:00")       # dinner seatings are 17:00, 18:30, 20:00, 21:30
    assert {v["availability_status"] for v in seven.venues} == {"other_times"}
    assert seven.venues[0]["availability"] == ("no dining table near 19:00; tables open "
                                               "10:00, 11:00, 12:00, 12:30, 13:00, 13:30, 14:00, 14:30, 15:00, "
                                               "17:00, 18:30, 20:00, 21:30")
    after = requests.get(provider + "/v1/debug/state", headers={"X-Service-Key": SERVICE_KEY}, timeout=5).json()
    assert after.get("holds") == before.get("holds") and after.get("reservations") == before.get("reservations")


@pytest.mark.parametrize("said, at", [("brunch", "11:00"), ("lunch", "12:30"), ("10am", "10:00"),
                                      ("noon", "12:00"), ("1pm", "13:00"), ("2:30pm", "14:30"), ("3pm", "15:00")])
def test_brunch_and_lunch_find_tables_where_they_are_served(provider, said, at):
    # the named times and the time picker's daytime starts each land on a demo seating
    want = time_text.to_clock(said)
    assert want == at
    r = vs.scout(PLACES, WANTED, DAY, 4, want)
    assert r.status == "ok" and {v["availability_status"] for v in r.venues} == {"open"}


def test_lunch_at_a_dinner_only_place_shows_other_times(provider):
    # Google says these places serve neither brunch nor lunch, so the demo venues have dinner seatings only
    r = vs.scout(DINNER_ONLY, WANTED, DAY, 4, "12:30")
    assert r.status == "only_other_times" and {v["availability_status"] for v in r.venues} == {"other_times"}
    assert r.venues[0]["availability"] == "no dining table near 12:30; tables open 17:00, 18:30, 20:00, 21:30"


def test_the_booking_service_down_is_reported_not_invented(seeded, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_URL", f"http://127.0.0.1:{free_port()}")      # nothing listens there
    r = vs.scout(PLACES, WANTED, DAY, 4, "18:30")
    assert r.status == "availability_unknown" and {v["availability_status"] for v in r.venues} == {"unknown"}


def test_the_tool_saves_only_the_kept_places_as_options_and_logs_the_scout(provider, monkeypatch):
    from sqlalchemy import select
    from app.agents import decisions, tools
    from app.db.models import Plan, PlanOption
    from app.db.session import session_scope
    from app.persistence.plans import record_participants
    from scripts.seed import sid
    anu, beste = str(sid("user", "anu")), str(sid("user", "beste"))
    chat = "scout-tool-chat"
    record_participants(chat, anu, None, [anu, beste])
    five = PLACES + [{"place_id": f"scout-{i}", "name": n, "address": f"{i} W Lake St, Chicago", "rating": r,
                      "price_level": "PRICE_LEVEL_MODERATE"} for i, (n, r) in ((4, ("Scout Delta", 4.2)), (5, ("Scout Eps", 4.0)))]
    monkeypatch.setattr(tools._places, "search_restaurants", lambda **kw: [dict(p) for p in five])
    out = tools.scout_venues.func(date=DAY, time_of_day="6:30pm", party_size=2,
                                  config={"configurable": {"user_id": anu, "thread_id": chat, "chat_id": chat}})
    assert out["status"] == "ok" and out["count"] == 3 and out["time"] == "18:30" and out["checked"] == 5
    assert all(v["option_id"] and v["availability_status"] == "open" for v in out["venues"])
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        options = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)))
        assert [o.name for o in options] == ["Scout Alpha", "Scout Beta", "Scout Gamma"]     # never the 4th or 5th
        assert not any(k in (options[0].snapshot or {}) for k in ("availability", "availability_status"))
        plan_id = str(plan.id)
    (row,) = decisions.decisions(conversation_id=chat, point="scout")
    assert row["route"] == "ok" and row["output"]["checked"] == 5 and row["output"]["shown"] == [o.name for o in options]
    assert row["plan_id"] == plan_id and row["output"]["party_size"] == 2


def test_the_runner_shows_the_scout_as_a_step_and_as_venue_cards():
    from app.agents import runner
    ok = {"status": "ok", "count": 2, "checked": 5, "venues": [{"name": "A"}, {"name": "B"}]}
    assert runner._step_for_tool("scout_venues", ok) == "Checked tables at 5 places: 2 can seat you"
    assert runner._places_from_tool("scout_venues", ok) == ok["venues"]
    none = {"status": "none_available", "count": 0, "checked": 5, "venues": []}
    assert runner._step_for_tool("scout_venues", none) == "Checked tables at 5 places: none free"
    assert runner._places_from_tool("scout_venues", none) is None
    down = {"status": "availability_unknown", "count": 3, "checked": 0, "venues": [{"name": "A"}]}
    assert runner._step_for_tool("scout_venues", down) == "Couldn't reach the booking system to check tables"
