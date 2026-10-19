"""S24e gate: the weather nudge fires once, about a day before a booked plan that is exposed to the weather, and
again only if the risk changes (a recorded forecast; never the live NWS; the message writer is faked).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agents import decisions, triggers
from app.agents.tools import rank_venues
from app.db.models import AgentTrigger, Message, Plan, PlanOption
from app.db.session import session_scope
from app.persistence.plans import record_participants
from app.services import weather
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
VENUES = [{"place_id": "wt-terrace", "name": "Terrace Bistro", "address": "1 W Lake St", "rating": 4.6,
           "lat": 41.8857, "lng": -87.6290, "outdoor_seating": True},
          {"place_id": "wt-cellar", "name": "Cellar Room", "address": "2 W Lake St", "rating": 4.5,
           "lat": 41.8858, "lng": -87.6291, "outdoor_seating": False}]


def writer(plan, fire):
    return f"[{fire.kind}] {fire.event}", "fake-model"


@pytest.fixture
def forecast(seeded, monkeypatch):
    """A switchable recorded forecast; remembers each call (only exposed plans in the window should cause one)."""
    state = {"risk": "rain", "calls": []}

    def fake(start, lat=None, lng=None, hours=2):
        state["calls"].append((start, lat))
        return weather.Forecast("ok", state["risk"], (state["risk"],) if state["risk"] != "none" else (),
                                "Showers Likely", 52, 54, 70, 12, hours)
    monkeypatch.setattr(weather, "forecast", fake)
    monkeypatch.setenv("SEATALL_TRIGGER_COOLDOWN_MINUTES", "0")
    return state


def booked_plan(chat, venue_name, hours_ahead=20):
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    rank_venues.func(venues=[dict(v) for v in VENUES], config={"configurable": {"user_id": ALBERTO, "thread_id": chat}})
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.status = "booked"
        plan.start_at = datetime.now(timezone.utc) + timedelta(hours=hours_ahead)
        plan.selected_option_id = s.scalar(select(PlanOption.id).where(PlanOption.plan_id == plan.id,
                                                                       PlanOption.name == venue_name))
        return str(plan.id)


def start_of(plan_id):
    with session_scope() as s:
        return s.get(Plan, uuid.UUID(plan_id)).start_at


def ours(plan_id):
    return [d for d in triggers.scan(writer) if d["plan_id"] == plan_id]


def test_rain_on_a_booked_outdoor_plan_is_posted_once_and_again_if_the_risk_changes(forecast):
    plan = booked_plan("wt-1", "Terrace Bistro")
    (done,) = ours(plan)
    assert done["kind"] == "weather_risk" and "rain is likely" in done["text"] and "outdoor seating" in done["text"]
    with session_scope() as s:
        msg = s.get(Message, done["message_id"])
        assert msg.sender_type == "agent" and str(msg.plan_id) == plan
        assert s.scalar(select(AgentTrigger.fingerprint).where(AgentTrigger.plan_id == uuid.UUID(plan))).endswith(":rain")
    assert ours(plan) == []                                      # the same forecast never posts twice
    forecast["risk"] = "cold"
    (again,) = ours(plan)
    assert again["kind"] == "weather_risk" and "cold" in again["text"]
    (row,) = [r for r in decisions.decisions(plan_id=plan, point="trigger") if r["output"]["kind"] == "weather_risk"][-1:]
    assert row["route"] == "post"


def test_an_indoor_booked_plan_gets_no_nudge_and_no_forecast_call(forecast):
    plan = booked_plan("wt-2", "Cellar Room")
    assert ours(plan) == []
    assert all(lat != 41.8858 for _, lat in forecast["calls"])     # not exposed: NWS isn't even asked for it


def test_a_plan_two_days_out_is_not_checked_yet(forecast):
    plan = booked_plan("wt-3", "Terrace Bistro", hours_ahead=48)
    assert ours(plan) == []
    assert all(start != start_of(plan) for start, _ in forecast["calls"])   # outside the window: not asked


def test_good_weather_says_nothing(forecast):
    forecast["risk"] = "none"
    plan = booked_plan("wt-4", "Terrace Bistro")
    assert ours(plan) == []
