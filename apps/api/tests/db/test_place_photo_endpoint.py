"""The photo endpoint and the place ids the plan screens use for photos (UX refresh B3; Google is faked).

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient

from app.services import place_photos
from scripts.seed import sid
from tests.db.test_hub import _private_plan

BESTE = str(sid("user", "beste"))
PID = "ChIJN1t_tDeuEmsRUsoyG83frY4"


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def photo(client, user=BESTE, place_id=PID):
    return client.get("/api/places/photo", params={"place_id": place_id, "user_id": user, "w": 400}, follow_redirects=False)


def test_a_photo_is_a_redirect_the_browser_keeps_for_a_day(client, monkeypatch):
    monkeypatch.setattr(place_photos, "photo_url", lambda pid, w: f"https://lh3.googleusercontent.com/{pid}-{w}")
    r = photo(client)
    assert r.status_code == 302 and r.headers["location"].endswith(f"{PID}-400")
    assert r.headers["cache-control"] == "private, max-age=86400"


def test_no_photo_is_a_404_remembered_for_an_hour(client, monkeypatch):
    monkeypatch.setattr(place_photos, "photo_url", lambda pid, w: None)
    r = photo(client)
    assert r.status_code == 404 and r.headers["cache-control"] == "private, max-age=3600"


def test_only_known_people_can_ask(client, monkeypatch):
    monkeypatch.setattr(place_photos, "photo_url", lambda pid, w: pytest.fail("Google was asked"))
    assert photo(client, user="00000000-0000-0000-0000-000000000000").status_code == 403


def test_plan_screens_get_each_places_id(client):
    plan_id = _private_plan("chat_photo_1")
    view = client.get(f"/api/plans/{plan_id}", params={"user_id": BESTE}).json()
    assert [o["place_id"] for o in view["options"]] == ["hub-a"]
    mine = lambda: client.get("/api/me/plans", params={"user_id": BESTE, "all": "true"}).json()["plans"]
    assert next(p for p in mine() if p["id"] == plan_id)["venue_place_id"] is None        # no vote yet: no place
    from app.persistence import votes
    votes.cast_vote(plan_id, BESTE, view["options"][0]["id"])
    assert next(p for p in mine() if p["id"] == plan_id)["venue_place_id"] == "hub-a"     # the top pick's photo
