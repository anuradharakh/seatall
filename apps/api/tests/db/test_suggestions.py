"""S9b gate: only the owner accepts or dismisses a suggestion; accepting changes the profile.

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import remember_preference
from app.data import directory
from app.db.models import MemorySuggestion, UserPreferences
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = "suggestion-chat"


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def suggest(field, values, quote, speaker=ALBERTO):
    cfg = {"configurable": {"user_id": speaker, "thread_id": CHAT}}
    remember_preference.func(kind="unclear", field=field, values=values, quote=quote, config=cfg)


def pending(client, user=ALBERTO):
    return client.get("/api/me/suggestions", params={"user_id": user}).json()["suggestions"]


def prefs(user):
    with session_scope() as s:
        p = s.get(UserPreferences, uuid.UUID(user))
        return p.dietary, p.cuisines_like, p.field_meta


def test_accepting_applies_it_to_the_profile_with_its_source(client):
    suggest("dietary", ["pescatarian"], "I mostly eat fish now")
    suggest("cuisines_like", ["thai"], "I've been into Thai lately")
    items = pending(client)
    assert {i["field"] for i in items} == {"dietary", "cuisines_like"} and pending(client, BESTE) == []

    dietary_id = next(i["id"] for i in items if i["field"] == "dietary")
    out = client.post(f"/api/me/suggestions/{dietary_id}/accept", params={"user_id": ALBERTO})
    assert out.status_code == 200 and out.json()["status"] == "accepted"
    dietary, likes, meta = prefs(ALBERTO)
    assert "pescatarian" in dietary and "Thai" not in (likes or [])
    assert meta["dietary"]["source"] == "accepted_suggestion"
    assert "pescatarian" in directory.USERS[ALBERTO]["preferences"]["dietary"]      # visible to the agent now


def test_dismissing_changes_nothing(client):
    thai = next(i["id"] for i in pending(client) if i["field"] == "cuisines_like")
    before = prefs(ALBERTO)
    assert client.post(f"/api/me/suggestions/{thai}/dismiss", params={"user_id": ALBERTO}).json()["status"] == "dismissed"
    assert prefs(ALBERTO) == before and pending(client) == []


def test_only_the_owner_can_resolve_and_only_once(client):
    suggest("vibes", ["quiet"], "I prefer quiet places", speaker=ALBERTO)
    sug = pending(client)[0]["id"]
    assert client.post(f"/api/me/suggestions/{sug}/accept", params={"user_id": BESTE}).status_code == 404   # not Beste's
    assert client.post(f"/api/me/suggestions/{uuid.uuid4()}/accept", params={"user_id": ALBERTO}).status_code == 404
    assert client.post(f"/api/me/suggestions/{sug}/accept", params={"user_id": ALBERTO}).status_code == 200
    assert client.post(f"/api/me/suggestions/{sug}/dismiss", params={"user_id": ALBERTO}).status_code == 409   # already resolved
    with session_scope() as s:
        assert s.get(MemorySuggestion, uuid.UUID(sug)).resolved_at is not None
