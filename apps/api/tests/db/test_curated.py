"""C6: curated events for each of your groups (or just you), from the stored events list, matched by meaning to what
the group loves doing and ordered by how many are free; nothing invented (a fake events list and embedding).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import User
from app.db.session import session_scope
from app.services import curated, events_search
from scripts.seed import sid

BESTE = str(sid("user", "beste"))
MOODS = []


def row(title, days, category="music"):
    start = (datetime.now(timezone.utc) + timedelta(days=days)).replace(hour=1, minute=0, second=0, microsecond=0)
    return {"id": uuid.uuid5(uuid.NAMESPACE_URL, f"curated:{title}"), "title": title, "category": category,
            "start_at": start, "end_at": None, "all_day": False, "timezone": "America/Chicago", "venue_name": "Empty Bottle",
            "neighborhood": None, "address": None, "price_text": "$18", "is_free": False, "url": "https://example.com/e",
            "summary": None, "confidence": "official", "sources": ["demo"], "series_key": None, "text_rank": 0,
            "similarity": None}


@pytest.fixture
def events(seeded, monkeypatch):
    rows = [row("Indie Rock Night", 2), row("Late Jazz Set", 4), row("Stand-up Showcase", 3, "comedy_theatre"),
            row("Bowling League Social", 5, "social")]
    monkeypatch.setattr(events_search, "_candidates", lambda engine, lo, hi, *a: [dict(r) for r in rows if lo <= r["start_at"] < hi])
    monkeypatch.setattr(events_search, "_engine", lambda: None)
    MOODS.clear()
    return rows


def fake_embed(words):
    MOODS.append(words)
    return None                                   # no vectors: the mood's words are used as keywords


def test_each_group_gets_at_most_three_events_from_the_list(events):
    from app.persistence.messages import save_message
    save_message(str(sid("group-chat", "seatall_team")), BESTE, "hi team")       # the group talked in last comes first
    out = curated.for_me(BESTE, embed=fake_embed)
    assert out["sections"][0]["name"] == "SeatAll Team"
    assert out["status"] == "ok" and out["sections"]
    titles = {r["title"] for r in events}
    for sec in out["sections"]:
        assert sec["kind"] == "group" and sec["conversation_id"] and len(sec["events"]) <= 3
        assert all(e["title"] in titles for e in sec["events"])           # nothing invented
    team = next(s for s in out["sections"] if s["name"] == "SeatAll Team")
    assert team["events"]
    assert any("Concert" in m and "Activity Venue" in m for m in MOODS)   # the team's interests, as the mood


def test_the_noticed_group_comes_first_even_when_quiet(events):
    """Home's one card (2026-11-03): "SeatAll noticed" shows the quiet group's events, so it's asked for first."""
    from app.persistence.messages import save_message
    save_message(str(sid("group-chat", "seatall_team")), BESTE, "hi team")       # the team talked last...
    wine = str(sid("group", "wine_thursday"))
    out = curated.for_me(BESTE, embed=fake_embed, first=wine)                   # ...but Wine Thursday is asked for
    assert out["sections"][0]["group_id"] == wine and len(out["sections"]) <= curated.MAX_GROUPS
    assert curated.for_me(BESTE, embed=fake_embed, first=str(uuid.uuid4()))["sections"][0]["name"] == "SeatAll Team"


def test_someone_in_no_group_gets_events_for_their_own_interests(events):
    from app.db.models import UserPreferences
    tag = uuid.uuid4().hex[:8]
    with session_scope() as s:
        loner = User(email=f"loner-{tag}@example.com", full_name="Lone Ranger", display_name="Lone", handle=f"loner{tag}")
        s.add(loner)
        s.flush()
        s.add(UserPreferences(user_id=loner.id, activity_interests=["karaoke"]))
        loner_id = str(loner.id)
    out = curated.for_me(loner_id, embed=fake_embed)
    assert [s["kind"] for s in out["sections"]] == ["you"] and out["sections"][0]["conversation_id"] is None
    assert any("Karaoke" in m for m in MOODS)                              # their own interests, by name


def test_the_events_list_down_says_so(seeded, monkeypatch):
    def down(*a, **k):
        raise events_search.EventsUnavailable("The events list isn't reachable right now.")
    monkeypatch.setattr(events_search, "_candidates", down)
    monkeypatch.setattr(events_search, "_engine", lambda: None)
    assert curated.for_me(BESTE, embed=fake_embed) == {"status": "unavailable", "sections": []}


def test_the_endpoint(events, monkeypatch):
    monkeypatch.setattr(events_search, "embed_mood", fake_embed)
    client = TestClient(__import__("main").app)
    r = client.get("/api/me/curated", params={"user_id": BESTE})
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert client.get("/api/me/curated", params={"user_id": str(uuid.uuid4())}).status_code in (403, 404)
