"""S24e gate: the check_weather tool picks the plan's venue and time, says whether the weather matters, and logs it
(a recorded forecast; never the live NWS).

Run with local Postgres up:  make test-db
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.agents import decisions, tools
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence.plans import record_participants
from app.services import weather
from scripts.seed import sid

ANU, BESTE = str(sid("user", "anu")), str(sid("user", "beste"))
DAY = (date.today() + timedelta(days=3)).isoformat()
CHI = ZoneInfo("America/Chicago")


def plan_with(chat, venues):
    record_participants(chat, ANU, None, [ANU, BESTE])
    tools.rank_venues.func(venues=venues, config=cfg(chat))
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.start_at = datetime.fromisoformat(f"{DAY}T19:00").replace(tzinfo=CHI)
        return str(plan.id)


def option(plan_id, name):
    from app.db.models import PlanOption
    with session_scope() as s:
        return s.scalar(select(PlanOption.id).where(PlanOption.plan_id == plan_id, PlanOption.name == name))


def cfg(chat):
    return {"configurable": {"user_id": ANU, "thread_id": chat, "chat_id": chat}}


@pytest.fixture
def rainy(monkeypatch):
    seen = []

    def fake(start, lat=None, lng=None, hours=2):
        seen.append((start, lat, lng, hours))
        return weather.Forecast("ok", "rain", ("rain",), "Showers Likely", 52, 54, 70, 12, hours)
    monkeypatch.setattr(weather, "forecast", fake)
    return seen


VENUES = [{"place_id": "w-1", "name": "Terrace Bistro", "address": "1 W Lake St", "rating": 4.6, "lat": 41.8857,
           "lng": -87.6290, "outdoor_seating": True},
          {"place_id": "w-2", "name": "Cellar Room", "address": "2 W Lake St", "rating": 4.5, "lat": 41.8858,
           "lng": -87.6291, "outdoor_seating": False}]


def test_the_plans_time_is_used_and_the_check_is_logged(seeded, rainy):
    chat = "weather-1"
    plan_with(chat, VENUES)
    out = tools.check_weather.func(config=cfg(chat))           # the plan's time, downtown (no option chosen yet)
    assert out["status"] == "ok" and out["risk"] == "rain" and out["precip_chance"] == 70
    start, lat, lng, hours = rainy[-1]
    assert start == datetime.fromisoformat(f"{DAY}T19:00").replace(tzinfo=CHI) and hours == 2
    (row,) = decisions.decisions(conversation_id=chat, point="weather")
    assert row["route"] == "ok" and row["output"]["risk"] == "rain"


def test_an_indoor_venue_gets_the_forecast_but_no_mention(seeded, rainy):
    chat = "weather-2"
    plan = plan_with(chat, VENUES)
    cellar = option(plan, "Cellar Room")
    out = tools.check_weather.func(option_id=str(cellar), config=cfg(chat))
    assert out["risk"] == "rain" and out["outdoor_exposed"] is False and out["mention"] is False
    assert rainy[-1][1:3] == (41.8858, -87.6291)                 # the venue's own location


def test_the_option_with_outdoor_seating_is_exposed(seeded, rainy):
    chat = "weather-3"
    plan = plan_with(chat, VENUES)
    terrace = option(plan, "Terrace Bistro")
    out = tools.check_weather.func(option_id=str(terrace), config=cfg(chat))
    assert out["outdoor_exposed"] is True and out["exposure_reasons"] == ["outdoor seating"] and out["mention"] is True


def test_no_plan_time_means_asking_and_no_venue_means_downtown(seeded, rainy):
    out = tools.check_weather.func(config=cfg("weather-none"))
    assert out["status"] == "needs_time"
    out = tools.check_weather.func(date=DAY, time_of_day="1pm", config=cfg("weather-none"))
    assert out["venue_name"] == "downtown Chicago" and rainy[-1][1:3] == (None, None)


def test_unknown_weather_is_reported_never_guessed(seeded, monkeypatch):
    monkeypatch.setattr(weather, "forecast", lambda *a, **k: weather.Forecast("unknown"))
    out = tools.check_weather.func(date=DAY, time_of_day="19:00", config=cfg("weather-4"))
    assert out["status"] == "unknown" and out["mention"] is False and "summary" not in out and "couldn't check" in out["message"]


def test_the_runner_shows_the_forecast_step():
    from app.agents import runner
    assert runner._step_for_tool("check_weather", {"status": "ok", "risk": "rain", "mention": True}) == "Checked the forecast: rain likely"
    assert runner._step_for_tool("check_weather", {"status": "ok", "risk": "rain", "mention": False}) == "Checked the forecast"
    assert runner._step_for_tool("check_weather", {"status": "unknown"}) == "Couldn't reach the weather service"


def test_routings_shadow_label_makes_a_park_plan_exposed(seeded, rainy):
    chat = "weather-park"
    plan = plan_with(chat, VENUES[1:])                           # only the indoor venue
    decisions.log_decision("routing", plan_id=plan, conversation_id=chat, user_id=ANU, input_summary="picnic?",
                           output={"label": "park_beach_lakefront", "where": "out"}, route="clear")
    out = tools.check_weather.func(config=cfg(chat))
    assert out["outdoor_exposed"] is True and out["mention"] is True
    assert out["exposure_reasons"] == ["an outdoor outing (Park / Beach / Lakefront)"]
