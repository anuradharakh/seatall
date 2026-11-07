"""Mood boards (UX refresh B5): your saved moods, only yours; they never search by themselves (no LLM).

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient

from app.memory import moods
from scripts.seed import sid

BESTE, MAYA = (str(sid("user", h)) for h in ("beste", "maya"))


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def save(client, user=BESTE, **body):
    body = {"title": "Candlelit night", "pictures": ["candlelit-dinner", "tapas-wine"], "vibes": ["Romantic", "cozy"],
            "context": "hidden  gem", **body}
    return client.post("/api/me/moods", params={"user_id": user}, json=body)


def mine(client, user=BESTE):
    return client.get("/api/me/moods", params={"user_id": user}).json()["moods"]


def test_a_saved_mood_comes_back_newest_first_in_our_words(client):
    first = save(client, title="First").json()
    second = save(client, title="  Second   mood ", vibes=["cozy", "Cozy"], context="").json()
    assert second["title"] == "Second mood" and second["vibes"] == ["cozy"] and second["context"] is None
    assert first["vibes"] == ["romantic", "cozy"] and first["context"] == "hidden gem"
    ids = [m["id"] for m in mine(client)]
    assert ids.index(second["id"]) < ids.index(first["id"])


def test_only_you_see_or_delete_your_moods(client):
    m = save(client).json()
    assert not any(x["id"] == m["id"] for x in mine(client, MAYA))
    assert client.delete(f"/api/me/moods/{m['id']}", params={"user_id": MAYA}).status_code == 404   # not "forbidden"
    assert client.delete(f"/api/me/moods/{m['id']}", params={"user_id": BESTE}).json() == {"deleted": True}
    assert not any(x["id"] == m["id"] for x in mine(client))
    assert client.delete(f"/api/me/moods/{m['id']}", params={"user_id": BESTE}).status_code == 404


def test_you_can_rename_a_mood_and_change_its_pictures_but_nobody_else_can(client):
    m = save(client, context="hidden gem").json()
    body = {"title": " Sunday   brunch ", "pictures": ["brunch-plate", "terrace", "wine-toast"], "vibes": ["Casual", "outdoor"], "context": None}
    r = client.put(f"/api/me/moods/{m['id']}", params={"user_id": BESTE}, json=body)
    assert r.status_code == 200
    got = r.json()
    assert got["id"] == m["id"] and got["created_at"] == m["created_at"]          # the same mood, same date
    assert got["title"] == "Sunday brunch" and got["pictures"] == body["pictures"] and got["vibes"] == ["casual", "outdoor"]
    assert got["context"] is None
    assert next(x for x in mine(client) if x["id"] == m["id"])["title"] == "Sunday brunch"
    assert client.put(f"/api/me/moods/{m['id']}", params={"user_id": MAYA}, json=body).status_code == 404
    assert next(x for x in mine(client) if x["id"] == m["id"])["title"] == "Sunday brunch"   # untouched by the refused change
    assert client.put(f"/api/me/moods/{m['id']}", params={"user_id": BESTE}, json={**body, "pictures": []}).status_code == 422
    assert client.put("/api/me/moods/00000000-0000-0000-0000-000000000000", params={"user_id": BESTE}, json=body).status_code == 404


@pytest.mark.parametrize("body", [
    {"title": ""}, {"title": "x" * 61}, {"pictures": []}, {"pictures": ["https://example.com/a.jpg"]},
    {"pictures": [f"p{i}" for i in range(13)]}, {"vibes": ["a", "b", "c", "d", "e", "f"]}, {"vibes": ["x" * 31]},
    {"context": "y" * 201},
])
def test_bad_moods_are_refused(client, body):
    assert save(client, **body).status_code == 422


def test_there_is_a_limit_per_person(client, monkeypatch):
    monkeypatch.setattr(moods, "MAX_MOODS", len(mine(client)))
    r = save(client)
    assert r.status_code == 422 and "delete one first" in r.json()["detail"]


def test_an_unknown_person_has_no_moods(client):
    assert client.get("/api/me/moods", params={"user_id": "00000000-0000-0000-0000-000000000000"}).status_code == 404
