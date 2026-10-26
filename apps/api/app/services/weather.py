"""Weather for a plan's place and time (S24e), from the US National Weather Service (api.weather.gov).

Free, no key; it asks for an identifying User-Agent (SEATALL_NWS_USER_AGENT; never a person's email). The flow:
/points/{lat},{lng} gives the gridpoint's hourly forecast URL, which gives about 156 hourly periods (6.5 days).
The facts come from here; the agent only phrases them, and never states weather this didn't return.

forecast() returns a Forecast with `status`:
  ok              the hours of the outing are in the forecast: summary, temperature, chance of rain, wind, risk
  too_far_ahead   the outing is beyond the forecast (about a week)
  past            the outing has already started
  unknown         the service didn't answer (or answered something unexpected): say so, never guess
and a `risk`: none | rain | wind | cold | heat (the first that applies, in that order; `risks` lists all of them).
Gridpoints are cached for a day, hourly forecasts for SEATALL_WEATHER_CACHE_MINUTES (60): NWS updates them hourly.
"""

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import requests

log = logging.getLogger(__name__)

BASE = "https://api.weather.gov"
DOWNTOWN_CHICAGO = (41.8781, -87.6298)
TIMEOUT = 6

# Risk thresholds over the outing's hours (hourly periods; NWS gives no gusts there, so wind is sustained speed)
RAIN_CHANCE = 50          # % chance of precipitation in any hour
WIND_MPH = 20             # sustained wind in any hour
COLD_F = 40               # the lowest temperature
HEAT_F = 90               # the highest temperature
RISK_ORDER = ("rain", "wind", "cold", "heat")


def user_agent() -> str:
    return os.getenv("SEATALL_NWS_USER_AGENT", "SeatAll (UChicago capstone; https://github.com/anuradharakh/seatall_poc)")


def cache_seconds() -> int:
    return 60 * int(os.getenv("SEATALL_WEATHER_CACHE_MINUTES", "60"))


@dataclass(frozen=True)
class Forecast:
    status: str                              # ok | too_far_ahead | past | unknown
    risk: str = "none"                       # none | rain | wind | cold | heat
    risks: tuple[str, ...] = ()
    summary: str = ""                        # NWS's short forecast for the first hour, e.g. "Chance Rain Showers"
    temp_f: int | None = None                # the outing's lowest .. highest
    temp_high_f: int | None = None
    precip_chance: int | None = None         # the highest hourly chance, %
    wind_mph: int | None = None              # the highest sustained wind
    hours: int = 0                           # how many forecast hours the outing covers
    updated: str | None = None               # when NWS last updated the forecast

    def as_dict(self) -> dict:
        # 0% rain, 0 mph wind and 0°F are facts; only what is unknown or empty is left out
        return {k: v for k, v in self.__dict__.items() if v is not None and v != "" and v != () or k in ("risk", "status")}


# ── Pure: from NWS hourly periods to a forecast for the outing ───────────────────────────────────────────────

def _mph(text) -> int | None:
    """'10 mph' -> 10; '5 to 15 mph' -> 15."""
    nums = [int(n) for n in re.findall(r"\d+", str(text or ""))]
    return max(nums) if nums else None


def _fahrenheit(period: dict) -> int | None:
    t = period.get("temperature")
    if t is None:
        return None
    return round(t * 9 / 5 + 32) if period.get("temperatureUnit") == "C" else int(t)


def risks_for(temps: list[int], precip: list[int], winds: list[int]) -> tuple[str, ...]:
    found = set()
    if precip and max(precip) >= RAIN_CHANCE:
        found.add("rain")
    if winds and max(winds) >= WIND_MPH:
        found.add("wind")
    if temps and min(temps) < COLD_F:
        found.add("cold")
    if temps and max(temps) > HEAT_F:
        found.add("heat")
    return tuple(r for r in RISK_ORDER if r in found)


def from_periods(periods: list[dict], start: datetime, hours: int = 2, updated: str | None = None) -> Forecast:
    """The forecast for [start, start + hours) from NWS hourly periods (start must be timezone-aware)."""
    def when(p, key):
        return datetime.fromisoformat(p[key])
    try:
        timed = [(when(p, "startTime"), when(p, "endTime"), p) for p in periods]
    except (KeyError, TypeError, ValueError):
        return Forecast("unknown")
    if not timed:
        return Forecast("unknown")
    end = start + timedelta(hours=max(1, hours))
    if end <= timed[0][0]:
        return Forecast("past")
    covered = [p for s, e, p in timed if s < end and e > start]
    if not covered or start >= timed[-1][1]:
        return Forecast("too_far_ahead")
    temps = [t for t in (_fahrenheit(p) for p in covered) if t is not None]
    precip = [int((p.get("probabilityOfPrecipitation") or {}).get("value") or 0) for p in covered]
    winds = [w for w in (_mph(p.get("windSpeed")) for p in covered) if w is not None]
    risks = risks_for(temps, precip, winds)
    return Forecast("ok", risks[0] if risks else "none", risks, covered[0].get("shortForecast") or "",
                    min(temps) if temps else None, max(temps) if temps else None,
                    max(precip) if precip else None, max(winds) if winds else None, len(covered), updated)


# ── NWS, cached ───────────────────────────────────────────────────────────────────────────────────────────────

_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _get(url: str) -> dict:
    resp = requests.get(url, headers={"User-Agent": user_agent(), "Accept": "application/geo+json"}, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def _cached(key: str, seconds: int, fetch):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
    value = fetch()
    with _lock:
        _cache[key] = (now + seconds, value)
    return value


def _hourly(lat: float, lng: float) -> tuple[list[dict], str | None]:
    point = f"{lat:.4f},{lng:.4f}"
    url = _cached(f"points:{point}", 24 * 3600, lambda: _get(f"{BASE}/points/{point}")["properties"]["forecastHourly"])
    props = _cached(f"hourly:{url}", cache_seconds(), lambda: _get(url)["properties"])
    return props.get("periods") or [], props.get("updateTime")


def forecast(start: datetime, lat: float | None = None, lng: float | None = None, hours: int = 2) -> Forecast:
    """The forecast for an outing at (lat, lng) starting at `start` (aware) for `hours`. Never raises."""
    if lat is None or lng is None:
        lat, lng = DOWNTOWN_CHICAGO
    try:
        periods, updated = _hourly(float(lat), float(lng))
    except Exception:
        log.warning("weather: NWS didn't answer for %s,%s", lat, lng, exc_info=True)
        return Forecast("unknown")
    return from_periods(periods, start, hours, updated)


def clear_cache() -> None:
    with _lock:
        _cache.clear()


# ── Is the plan exposed to the weather? (pure) ───────────────────────────────────────────────────────────────

def exposure(venue: dict | None, activity_key: str | None = None) -> tuple[bool, list[str]]:
    """Whether the weather matters for this plan, and why: the venue has outdoor seating or is a rooftop, or the
    outing itself is outdoors (routing's activity, even in shadow mode: a park, the beach, a market). An indoor
    restaurant is not exposed, so SeatAll says nothing about the weather there unless someone asks."""
    from app.registry import outings
    reasons = []
    v = venue or {}
    if v.get("outdoor_seating"):
        reasons.append("outdoor seating")
    if "rooftop" in f"{v.get('name') or ''} {v.get('type') or ''}".lower():
        reasons.append("a rooftop")
    activity = outings.lookup(activity_key)
    if activity is not None and str(activity.facts.get("indoor_outdoor", "")).lower().startswith("outdoor"):
        reasons.append(f"an outdoor outing ({activity.name})")
    return bool(reasons), reasons


def plan_venue(session, plan, option_id=None) -> dict | None:
    """The venue to forecast for (an option's saved snapshot: name, type, lat, lng, outdoor_seating): the given
    option, else the plan's chosen one, else its booked one; None for downtown."""
    from sqlalchemy import select
    from app.db.models import Booking, PlanOption
    from app.persistence.messages import _uuid
    oid = _uuid(option_id) if option_id else (plan.selected_option_id or session.scalar(
        select(Booking.option_id).where(Booking.plan_id == plan.id, Booking.status == "confirmed")))
    opt = session.get(PlanOption, oid) if oid else None
    if opt is None or opt.plan_id != plan.id:
        return None
    return {**(opt.snapshot or {}), "name": opt.name}
