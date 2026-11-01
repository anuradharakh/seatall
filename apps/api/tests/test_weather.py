"""S24e: the weather service, from recorded NWS answers (tests never call api.weather.gov)."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import requests

from app.services import weather

NWS = Path(__file__).parent / "fixtures" / "nws"
POINTS = json.loads((NWS / "points_downtown.json").read_text())         # recorded 2026-10-19
HOURLY = json.loads((NWS / "hourly_downtown.json").read_text())
CHI = ZoneInfo("America/Chicago")
T0 = datetime(2026, 10, 24, 18, 0, tzinfo=CHI)


def hours(n=8, start=T0 - timedelta(hours=2), temp=60, rain=10, wind="10 mph", unit="F", summary="Mostly Cloudy", **at):
    """Hourly periods shaped like NWS's; `at={hour_index: {field: value}}` overrides single hours."""
    out = []
    for i in range(n):
        s = start + timedelta(hours=i)
        p = {"number": i + 1, "startTime": s.isoformat(), "endTime": (s + timedelta(hours=1)).isoformat(),
             "temperature": temp, "temperatureUnit": unit, "probabilityOfPrecipitation": {"value": rain},
             "windSpeed": wind, "shortForecast": summary}
        p.update(at.get(f"h{i}", {}))
        out.append(p)
    return out


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    weather.clear_cache()
    monkeypatch.setattr(weather.requests, "get", lambda *a, **k: pytest.fail("tests must never call the live NWS"))


def fake_nws(monkeypatch, periods, calls=None):
    def get(url):
        if calls is not None:
            calls.append(url)
        if "/points/" in url:
            return POINTS
        return {"properties": {"periods": periods, "updateTime": "2026-10-24T12:00:00+00:00"}}
    monkeypatch.setattr(weather, "_get", get)


def test_a_mild_evening_has_no_risk():
    f = weather.from_periods(hours(), T0)
    assert (f.status, f.risk, f.temp_f, f.precip_chance, f.wind_mph, f.hours) == ("ok", "none", 60, 10, 10, 2)


@pytest.mark.parametrize("kw, risk", [
    ({"h3": {"probabilityOfPrecipitation": {"value": 70}}}, "rain"),    # one rainy hour of the outing is enough
    ({"h2": {"windSpeed": "15 to 25 mph"}}, "wind"),
    ({"h3": {"temperature": 38}}, "cold"),
    ({"h2": {"temperature": 93}}, "heat"),
])
def test_each_risk(kw, risk):
    assert weather.from_periods(hours(**kw), T0).risk == risk


def test_hours_outside_the_outing_dont_count():
    rainy_later = hours(h6={"probabilityOfPrecipitation": {"value": 90}})      # 22:00, after a 2-hour outing
    assert weather.from_periods(rainy_later, T0, hours=2).risk == "none"
    assert weather.from_periods(rainy_later, T0, hours=5).risk == "rain"


def test_several_risks_come_in_order_rain_first():
    f = weather.from_periods(hours(temp=35, rain=60, wind="22 mph"), T0)
    assert f.risks == ("rain", "wind", "cold") and f.risk == "rain"


def test_thresholds_are_exact():
    edge = weather.from_periods(hours(temp=weather.COLD_F, rain=weather.RAIN_CHANCE - 1, wind=f"{weather.WIND_MPH - 1} mph"), T0)
    assert edge.risk == "none"
    assert weather.from_periods(hours(rain=weather.RAIN_CHANCE), T0).risk == "rain"


def test_celsius_is_converted():
    assert weather.from_periods(hours(temp=3, unit="C"), T0).temp_f == 37


def test_beyond_the_forecast_and_in_the_past():
    assert weather.from_periods(hours(), T0 + timedelta(days=8)).status == "too_far_ahead"
    assert weather.from_periods(hours(), T0 - timedelta(days=1)).status == "past"


def test_a_garbled_answer_is_unknown():
    assert weather.from_periods([{"startTime": "soon"}], T0).status == "unknown"
    assert weather.from_periods([], T0).status == "unknown"


def test_the_recorded_real_forecast_parses():
    periods = HOURLY["properties"]["periods"]
    start = datetime.fromisoformat(periods[3]["startTime"])
    f = weather.from_periods(periods, start, 2, HOURLY["properties"]["updateTime"])
    assert f.status == "ok" and f.hours == 2 and f.summary and f.temp_f is not None and f.risk in ("none",) + weather.RISK_ORDER


def test_forecast_uses_the_venue_then_downtown_and_caches(monkeypatch):
    calls = []
    fake_nws(monkeypatch, hours(), calls)
    assert weather.forecast(T0, 41.8853, -87.6229).status == "ok"
    assert calls[0].endswith("/points/41.8853,-87.6229") and "gridpoints/LOT/76,73" in calls[1]
    weather.forecast(T0, 41.8853, -87.6229)
    assert len(calls) == 2                                                   # both cached
    weather.forecast(T0)                                                     # no venue location: downtown
    assert calls[-1].endswith("/points/41.8781,-87.6298") and len(calls) == 3  # same gridpoint: forecast cached


def test_the_service_down_is_unknown_never_a_guess(monkeypatch):
    def down(url):
        raise requests.ConnectionError("no route")
    monkeypatch.setattr(weather, "_get", down)
    f = weather.forecast(T0, 41.88, -87.62)
    assert f.status == "unknown" and f.risk == "none" and f.summary == "" and f.temp_f is None


def test_the_user_agent_identifies_seatall_not_a_person():
    assert "SeatAll" in weather.user_agent() and "@" not in weather.user_agent()


# ── Is the plan exposed to the weather? ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("venue, activity, exposed, reason", [
    ({"name": "Alla Vita", "outdoor_seating": True}, None, True, "outdoor seating"),
    ({"name": "Cindy's Rooftop", "outdoor_seating": False}, None, True, "a rooftop"),
    ({"name": "Alla Vita", "outdoor_seating": False}, "restaurant_meal", False, None),
    (None, "park_beach_lakefront", True, "an outdoor outing (Park / Beach / Lakefront)"),
    (None, "market_street_festival", True, "an outdoor outing (Market / Street Festival)"),
    (None, "activity_venue", False, None),                                  # bowling is indoors
    (None, None, False, None),
])
def test_exposure(venue, activity, exposed, reason):
    got, reasons = weather.exposure(venue, activity)
    assert got is exposed and (reason in reasons if reason else reasons == [])


def test_places_now_asks_for_outdoor_seating():
    from app.services.places_service import PlacesService
    svc = PlacesService.__new__(PlacesService)
    (out,) = svc.normalize([{"id": "x", "displayName": {"text": "Alla Vita"}, "outdoorSeating": True,
                             "location": {"latitude": 41.88, "longitude": -87.65}}])
    assert out["outdoor_seating"] is True and (out["lat"], out["lng"]) == (41.88, -87.65)
