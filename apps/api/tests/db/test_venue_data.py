"""Venue data comes from the search, never from the model's copy (Google Places is faked; no LLM).

Replays the report: search_restaurants returned Bar La Rue with its address and place_id, the model passed
rank_venues only {"name", "rating", "price_level", "open_now"}, so the card had no address and Bar La Rue was never
saved as an option (nobody could vote for or book it).
Run with local Postgres up:  make test-db
"""

import pytest
from sqlalchemy import select

from app.agents import tools
from app.agents.tools import rank_venues, search_restaurants
from app.db.models import Plan, PlanOption
from app.db.session import session_scope
from scripts.seed import sid

BESTE = str(sid("user", "beste"))
BAR_LA_RUE = {"place_id": "ChIJ-bar-la-rue", "name": "Bar La Rue", "address": "820 W Fulton St, Chicago, IL 60661, USA",
              "rating": 4.8, "price_level": "PRICE_LEVEL_EXPENSIVE", "open_now": True, "lat": 41.887, "lng": -87.648}
GEMINI = {"place_id": "ChIJ-gemini", "name": "GEMINI", "address": "2075 N Lincoln Ave, Chicago, IL 60614, USA",
          "rating": 4.6, "price_level": "PRICE_LEVEL_MODERATE"}
STRIPPED = {"name": "Bar La Rue", "rating": 4.8, "price_level": "PRICE_LEVEL_EXPENSIVE", "open_now": True}   # the model's copy


@pytest.fixture
def places(monkeypatch):
    calls = []

    def fake(query, city, max_results):
        calls.append(query)
        return [v for v in (BAR_LA_RUE, GEMINI) if query in ("lively restaurants", v["name"])][:max_results]
    monkeypatch.setattr(tools._places, "search_restaurants", fake)
    return calls


def _cfg(chat):
    return {"configurable": {"user_id": BESTE, "thread_id": chat}}


def _options(chat):
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        return {o.name: o.area for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id))}


def test_a_venue_the_model_stripped_gets_its_address_and_is_saved(seeded, places):
    cfg = _cfg("venue-data-1")                                           # one run: search, then rank
    search_restaurants.func(vibe="lively", config=cfg)
    out = rank_venues.func(venues=[STRIPPED, GEMINI], budget_tier=3, config=cfg)
    bar = next(v for v in out["ranked_venues"] if v["name"] == "Bar La Rue")
    assert bar["address"] == BAR_LA_RUE["address"] and bar["place_id"] == BAR_LA_RUE["place_id"] and bar["option_id"]
    assert _options("venue-data-1") == {"Bar La Rue": BAR_LA_RUE["address"], "GEMINI": GEMINI["address"]}
    assert places == ["lively restaurants"]                              # no extra lookup was needed


def test_a_later_turn_fills_venues_from_the_plans_saved_options(seeded, places):
    first = _cfg("venue-data-2")
    search_restaurants.func(vibe="lively", config=first)
    rank_venues.func(venues=[BAR_LA_RUE, GEMINI], config=first)
    later = _cfg("venue-data-2")                                         # a new run ("cheaper"): no search this time
    out = rank_venues.func(venues=[STRIPPED], budget_tier=2, config=later)
    assert out["ranked_venues"][0]["address"] == BAR_LA_RUE["address"]
    assert places == ["lively restaurants"]


def test_an_unknown_stripped_venue_is_looked_up_once_and_only_kept_if_the_name_matches(seeded, places):
    out = rank_venues.func(venues=[STRIPPED], config=_cfg("venue-data-3"))   # never searched in this run
    assert out["ranked_venues"][0]["place_id"] == BAR_LA_RUE["place_id"] and places == ["Bar La Rue"]
    other = rank_venues.func(venues=[{"name": "Nowhere Bar", "rating": 4.0}], config=_cfg("venue-data-4"))
    assert "place_id" not in other["ranked_venues"][0]                  # no match: nothing is made up
