"""S24d gate: the Venue Scout against the real demo booking service (started by the `provider` fixture), and with
the service down. Google Places is not called: the places are given.

Run with local Postgres up:  make test-db
"""

from datetime import date, timedelta

from app.services import venue_scout as vs
from tests.db.conftest import free_port

PLACES = [{"place_id": f"scout-{i}", "name": n, "address": f"{i} W Randolph St, Chicago", "rating": r,
           "price_level": "PRICE_LEVEL_MODERATE"}
          for i, (n, r) in enumerate([("Scout Alpha", 4.8), ("Scout Beta", 4.6), ("Scout Gamma", 4.4)], 1)]
WANTED = {"cuisines": [], "dietary": [], "avoid": [], "budget_target": 35}
DAY = (date.today() + timedelta(days=6)).isoformat()


def test_a_dinner_scout_finds_tables_and_never_holds_one(provider):
    import requests
    from tests.db.conftest import SERVICE_KEY
    before = requests.get(provider + "/v1/debug/state", headers={"X-Service-Key": SERVICE_KEY}, timeout=5).json()
    r = vs.scout(PLACES, WANTED, DAY, 4, "18:30")
    assert r.status == "ok" and [v["name"] for v in r.venues] == ["Scout Alpha", "Scout Beta", "Scout Gamma"]
    assert {v["availability_status"] for v in r.venues} == {"open"} and r.checked == 3
    seven = vs.scout(PLACES, WANTED, DAY, 4, "19:00")       # demo seatings are 17:00, 18:30, 20:00, 21:30
    assert {v["availability_status"] for v in seven.venues} == {"other_times"}
    assert seven.venues[0]["availability"] == "no table near 19:00; open 17:00, 18:30, 20:00, 21:30"
    after = requests.get(provider + "/v1/debug/state", headers={"X-Service-Key": SERVICE_KEY}, timeout=5).json()
    assert after.get("holds") == before.get("holds") and after.get("reservations") == before.get("reservations")


def test_lunch_shows_other_times_because_the_demo_venues_only_have_dinner(provider):
    # the demo service has dinner slots only (17:00-21:30); daytime slots are the booking service's next step
    r = vs.scout(PLACES, WANTED, DAY, 4, "12:30")
    assert r.status == "ok" and {v["availability_status"] for v in r.venues} == {"other_times"}
    assert r.venues[0]["availability"].startswith("no table near 12:30; open 17:")


def test_the_booking_service_down_is_reported_not_invented(seeded, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_URL", f"http://127.0.0.1:{free_port()}")      # nothing listens there
    r = vs.scout(PLACES, WANTED, DAY, 4, "18:30")
    assert r.status == "availability_unknown" and {v["availability_status"] for v in r.venues} == {"unknown"}
