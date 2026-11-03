"""C14: nearby places with a table for "Suggest a different place": found for the plan's day, time and party, nothing
saved by looking; a pick adds the place after the plan's options (a guest's pick is also suggested to the organizer);
a pick is looked up again, never taken from the browser (a fake search and table check; no Places, no booking service).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Plan, PlanOption, PlanSuggestion
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.services import nearby, venue_scout
from scripts.seed import sid

ALBERTO, BESTE, TOM = (str(sid("user", h)) for h in ("alberto", "beste", "tom"))
SEARCHED = []


def place(name, i):
    return {"place_id": f"near-{name.lower()}", "name": name, "address": f"{100 + i} W Randolph St, Chicago",
            "rating": 4.8 - 0.1 * i, "review_count": 300, "price_level": "PRICE_LEVEL_MODERATE", "type": "restaurant",
            "vegetarian": True, "dine_in": True, "reservable": True}


@pytest.fixture
def plan(seeded, monkeypatch):
    from app.agents import tools
    monkeypatch.setattr(tools, "_find_places", lambda q, max_results=5: SEARCHED.append(q) or
                        [place("Avec", 0), place("Gamma", 1), place("Delta", 2)])
    tables = {"near-avec": venue_scout.Check("open", ("19:00",)), "near-gamma": venue_scout.Check("other_times", ("20:00",)),
              "near-delta": venue_scout.Check("no_tables")}
    monkeypatch.setattr(venue_scout, "_check_venue", lambda v, d, p, w: tables[v["place_id"]])
    chat = f"nearby-{uuid.uuid4().hex[:6]}"
    plan_store.record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    pid = plan_store.current_plan_id(chat)
    with session_scope() as s:
        p = s.get(Plan, uuid.UUID(pid))
        p.start_at = (datetime.now(timezone.utc) + timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
        p.area_preference = "West Loop"
        plan_store.save_options(s, p, [{**place("Avec", 0), "group_match_score": 90, "match_reasons": []}])
    SEARCHED.clear()
    return pid


def _options(pid):
    with session_scope() as s:
        return [(o.name, o.rank) for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == uuid.UUID(pid)).order_by(PlanOption.rank))]


def test_found_near_the_plans_area_with_tables_and_nothing_saved(plan):
    out = nearby.find(plan, BESTE)
    assert SEARCHED == ["restaurants in West Loop"]
    assert [v["name"] for v in out["venues"]] == ["Gamma"]          # Avec is already an option, Delta has no table
    assert out["venues"][0]["table_check"]["party"] == 2 and out["party_size"] == 2
    assert _options(plan) == [("Avec", 1)]                           # looking saves nothing


def test_a_guests_pick_is_added_last_and_suggested_to_the_organizer(plan):
    out = nearby.pick(plan, BESTE, "near-gamma")
    assert out["suggested"] is True and out["name"] == "Gamma"
    assert _options(plan) == [("Avec", 1), ("Gamma", 2)]
    with session_scope() as s:
        sug = s.scalar(select(PlanSuggestion).where(PlanSuggestion.plan_id == uuid.UUID(plan), PlanSuggestion.kind == "venue"))
    assert sug is not None and str(sug.proposed_option_id) == out["option_id"]


def test_the_organizers_pick_is_just_added(plan):
    assert nearby.pick(plan, ALBERTO, "near-gamma")["suggested"] is False
    assert _options(plan) == [("Avec", 1), ("Gamma", 2)]


def test_only_real_results_people_in_the_plan_and_table_outings(plan):
    from app.persistence.plan_chat import PlanActionError
    with pytest.raises(PlanActionError):
        nearby.pick(plan, BESTE, "made-up-place")                    # not in the results: nothing saved
    with pytest.raises(PlanActionError):
        nearby.find(plan, TOM)                                       # not in the plan
    with session_scope() as s:
        s.get(Plan, uuid.UUID(plan)).subcategory = "activity_venue"  # bowling: not booked as a table
    SEARCHED.clear()
    assert nearby.find(plan, BESTE)["status"] == "not_a_table_outing" and SEARCHED == []


def test_the_endpoints(plan):
    client = TestClient(__import__("main").app)
    r = client.get(f"/api/plans/{plan}/nearby", params={"user_id": BESTE})
    assert r.status_code == 200 and r.json()["venues"][0]["place_id"] == "near-gamma"
    r = client.post(f"/api/plans/{plan}/nearby/near-gamma", params={"user_id": BESTE})
    assert r.status_code == 200 and r.json()["suggested"] is True
    assert client.get(f"/api/plans/{plan}/nearby", params={"user_id": TOM}).status_code == 403
