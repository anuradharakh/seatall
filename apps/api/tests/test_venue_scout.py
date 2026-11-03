"""S24d: the Venue Scout's choices, with a fake booking service (no network, no database)."""

import pytest

from app.services import booking_provider as provider
from app.services import venue_scout as vs
from app.services.venue_scout import Check

PLACES = [{"place_id": f"p{i}", "name": n, "rating": r, "price_level": "PRICE_LEVEL_MODERATE"}
          for i, (n, r) in enumerate([("Alpha", 4.9), ("Beta", 4.7), ("Gamma", 4.5), ("Delta", 4.3), ("Eps", 4.1), ("Zeta", 4.0)], 1)]
WANTED = {"cuisines": [], "dietary": [], "avoid": [], "budget_target": 35}
DINNER = ["17:00", "17:30", "18:00", "18:30", "19:00", "19:30", "20:00"]


def fake_service(monkeypatch, by_name: dict, down: bool = False):
    """by_name: venue name -> open times, None (can't seat the party) or "error"."""
    def check(place, date, party_size, want):
        if down:
            raise provider.ProviderUnavailable("down")
        got = by_name.get(place["name"], DINNER)
        if got == "error":
            return Check("unknown")
        return vs.classify(got, want, 8, None, lambda ts, w: w in ts)
    monkeypatch.setattr(vs, "_check_venue", check)


def names(result):
    return [v["name"] for v in result.venues]


def test_venues_with_tables_are_kept_in_rank_order(monkeypatch):
    fake_service(monkeypatch, {})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert r.status == "ok" and names(r) == ["Alpha", "Beta", "Gamma"] and r.checked == 5
    assert r.venues[0]["availability_status"] == "open" and r.venues[0]["availability"].startswith("a dining table near 19:00")


def test_the_top_venue_full_is_skipped(monkeypatch):
    fake_service(monkeypatch, {"Alpha": []})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert names(r) == ["Beta", "Gamma", "Delta"] and r.dropped == {"no_tables": 1}


def test_a_venue_too_small_for_the_group_is_dropped(monkeypatch):
    fake_service(monkeypatch, {"Alpha": None, "Beta": None})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 12, None)
    assert names(r) == ["Gamma", "Delta", "Eps"] and r.dropped == {"too_small": 2}


def test_tables_near_the_time_come_before_other_times_that_day(monkeypatch):
    fake_service(monkeypatch, {"Alpha": ["17:00", "17:30"], "Beta": ["17:00"]})      # nothing at 19:00
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert names(r) == ["Gamma", "Delta", "Eps"]                                     # open at 19:00 first
    fake_service(monkeypatch, {n: ["17:00"] for n in ("Alpha", "Beta", "Gamma", "Delta")})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert names(r)[0] == "Eps" and r.venues[1]["availability_status"] == "other_times"
    assert r.venues[1]["availability"] == "no dining table near 19:00; tables open 17:00"


def test_each_kept_venue_carries_its_table_check_for_the_card(monkeypatch):
    """Readiness plan A6: the options card shows a table line from this (the `availability` sentence is the agent's)."""
    fake_service(monkeypatch, {})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert r.venues[0]["table_check"] == {"status": "open", "near": "19:00", "times": DINNER[:4]}
    fake_service(monkeypatch, {n: ["17:00", "21:30"] for n in ("Alpha", "Beta", "Gamma", "Delta", "Eps")})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert r.venues[0]["table_check"] == {"status": "other_times", "near": "19:00", "times": ["17:00", "21:30"]}


def test_nothing_available_says_why(monkeypatch):
    fake_service(monkeypatch, {"Alpha": [], "Beta": [], "Gamma": None, "Delta": [], "Eps": "error"})
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert r.status == "none_available" and r.venues == []
    assert r.dropped == {"no_tables": 3, "too_small": 1, "unknown": 1} and r.checked == 5


def test_the_booking_service_down_shows_ranked_venues_as_unknown(monkeypatch):
    fake_service(monkeypatch, {}, down=True)
    r = vs.scout(PLACES, WANTED, "2026-10-30", 4, "19:00")
    assert r.status == "availability_unknown" and names(r) == ["Alpha", "Beta", "Gamma"]
    assert {v["availability_status"] for v in r.venues} == {"unknown"}
    assert "didn't answer" in r.venues[0]["availability"]


def test_without_a_date_or_party_size_nothing_is_checked(monkeypatch):
    fake_service(monkeypatch, {}, down=True)                    # would raise if it were called
    r = vs.scout(PLACES, WANTED, None, 4, None)
    assert r.status == "not_checked" and len(r.venues) == 3 and r.venues[0]["availability_status"] == "not_checked"


def test_no_search_results():
    assert vs.scout([], WANTED, "2026-10-30", 4, None).status == "no_results"


def test_only_the_top_candidates_are_checked(monkeypatch):
    seen = []
    fake_service(monkeypatch, {})
    real = vs._check_venue
    monkeypatch.setattr(vs, "_check_venue", lambda p, *a: (seen.append(p["name"]), real(p, *a))[1])
    monkeypatch.setenv("SEATALL_SCOUT_CANDIDATES", "4")
    vs.scout(PLACES, WANTED, "2026-10-30", 4, None)
    assert sorted(seen) == ["Alpha", "Beta", "Delta", "Gamma"]


@pytest.mark.parametrize("times, want, status", [
    (None, "19:00", "too_small"), ([], "19:00", "no_tables"), (["19:00"], "19:00", "open"),
    (["17:00"], "19:00", "other_times"), (["17:00"], None, "open"),
])
def test_classify(times, want, status):
    assert vs.classify(times, want, near=lambda ts, w: w in ts).status == status


def test_the_note_lists_the_open_times():
    assert vs.summary(Check("open", ("17:00", "18:30", "20:00")), None) == "dining tables open 17:00, 18:30, 20:00"
    many = tuple(f"{h}:{m}" for h in range(12, 22) for m in ("00", "30"))
    assert vs.summary(Check("open", many), None) == "dining tables open 12:00–21:30"


def test_a_place_that_isnt_a_restaurant_is_never_table_checked(monkeypatch):
    # scenario traces: the demo booking service accepts any place, so a bowling alley "had openings at 5:00, 6:30 PM"
    seen = []
    fake_service(monkeypatch, {})
    real = vs._check_venue
    monkeypatch.setattr(vs, "_check_venue", lambda p, *a: (seen.append(p["name"]), real(p, *a))[1])
    places = [{**PLACES[0], "type": "bowling_alley"}, {**PLACES[1], "type": "restaurant"},
              {**PLACES[2], "type": "american_restaurant"}, {**PLACES[3], "type": "museum"}]
    r = vs.scout(places, WANTED, "2026-10-30", 4, "19:00")
    assert sorted(seen) == ["Beta", "Gamma"]                                        # only the places to eat
    assert names(r) == ["Beta", "Gamma", "Alpha"] and r.status == "ok"             # tables first, then the rest
    assert r.venues[2]["availability"] == "not a restaurant: no table to check (they book on the venue's site)"


def test_only_places_that_arent_restaurants_say_so():
    places = [{**p, "type": "bowling_alley"} for p in PLACES]
    r = vs.scout(places, WANTED, "2026-10-30", 4, "19:00")
    assert r.status == "no_tables_to_check" and {v["availability_status"] for v in r.venues} == {"not_a_restaurant"}


def test_the_search_query_says_what_kind_of_place():
    # "bowling" as a cuisine searched "bowling restaurants", so Google returned restaurants with lanes
    from app.agents.tools import _restaurant_query
    assert _restaurant_query(kind="bowling alley", area="South Loop") == "bowling alley in South Loop"
    assert _restaurant_query(cuisine="Thai", area="West Loop") == "Thai restaurants in West Loop"     # the default
    assert _restaurant_query(name="Alinea", kind="museum") == "Alinea"                               # a name wins


def test_a_places_outage_is_a_fact_not_a_crashed_run(monkeypatch):
    # a Places error or timeout used to crash the run ("Sorry, I couldn't finish that"); both searches say so instead
    from app.agents import tools

    def down(**kw):
        raise RuntimeError("Google Places is unavailable")
    monkeypatch.setattr(tools._places, "search_restaurants", down)
    cfg = {"configurable": {"user_id": "u", "thread_id": "t", "chat_id": "t", "run": {"user_message": "dinner"}}}
    for out in (tools.search_places.func(cuisine="thai", config=cfg), tools.scout_venues.func(cuisine="thai", config=cfg)):
        assert out["status"] == "search_unavailable" and out["venues"] == [] and "none are made up" in out["message"]


def test_google_brunch_and_lunch_reach_the_booking_service(monkeypatch):
    # what Google says a place serves picks the demo venue's service times (dinner only, or brunch/lunch too)
    from app.services.places_service import PlacesService
    svc = PlacesService.__new__(PlacesService)
    (place,) = svc.normalize([{"id": "x", "displayName": {"text": "Alla Vita"}, "servesBrunch": True}])
    assert (place["serves_brunch"], place["serves_lunch"]) == (True, None)
    sent = {}
    monkeypatch.setattr(provider, "_call", lambda method, path, **kw: sent.update(kw["json"]) or {})
    provider.register_venue(place)
    assert (sent["serves_brunch"], sent["serves_lunch"]) == (True, None)