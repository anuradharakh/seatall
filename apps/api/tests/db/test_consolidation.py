"""S9e gate: a finished plan becomes long-term memory — with the privacy rules enforced in code.

The extractor (Gemini) is replaced by a fake; storage, rules and endpoint are real.
Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues, resolve_participants
from app.db.models import Group, MemorySuggestion, Plan, PlanParticipant, UserPreferences
from app.db.session import session_scope
from app.memory import consolidation, notes
from app.memory import store as store_mod
from app.memory.consolidation import Candidate, Extraction
from scripts.seed import sid
from tests.db.fakes import fresh_store

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))
VENUE = {"place_id": "c-1", "name": "Kinmont", "address": "1 A St", "type": "seafood_restaurant", "price_level": "PRICE_LEVEL_EXPENSIVE"}


@pytest.fixture(scope="module")
def store(seeded, test_db_url):
    st = fresh_store(test_db_url)
    mp = pytest.MonkeyPatch()
    mp.setattr(store_mod, "get_store", lambda: st)
    yield st
    mp.undo()


@pytest.fixture(scope="module")
def plan(store):
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}
    resolve_participants.func(config=cfg, people_text="")
    option = rank_venues.func(venues=[VENUE], config=cfg)["ranked_venues"][0]["option_id"]
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        p.status, p.selected_option_id, p.start_at = "booked", uuid.UUID(option), datetime(2026, 10, 16, 18, 30, tzinfo=timezone.utc)
        return {"id": str(p.id), "group_id": p.group_id}


EXTRACTION = Extraction(group_summary="A pair who go out on Fridays and like quiet seafood.", candidates=[
    Candidate(type="group_fact", text="Usually goes out on Friday evenings", kind="habit"),
    Candidate(type="group_fact", text="Loved Kinmont for quiet seafood", kind="venue"),
    Candidate(type="user_note", text="Prefers quiet places on weeknights", person="Alberto", kind="preference"),
    Candidate(type="user_note", text="Zed likes loud bars", person="Zed"),                       # not in the plan: dropped
    Candidate(type="profile_candidate", person="Beste", field="cuisines_like", value="Korean", quote="I keep picking Korean"),
    Candidate(type="profile_candidate", person="Beste", field="dietary", value="vegan", quote="going vegan"),   # Beste declined dietary
    Candidate(type="profile_candidate", person="Alberto", field="dietary", value="vegetarian"),  # already true: no suggestion
    Candidate(type="user_note", text="Is transitioning to veganism", person="Beste"),            # a note about a declined field
    Candidate(type="group_fact", text="The group has a vegetarian and a gluten free eater"),      # so is this (Beste declined dietary)
])


def fake_extractor(seen: list):
    def run(context):
        seen.append(context)
        return EXTRACTION
    return run


def test_candidates_are_kept_or_dropped_by_the_privacy_rules(plan, store):
    with session_scope() as s:
        s.get(UserPreferences, uuid.UUID(BESTE)).declined_fields = ["dietary"]
    seen = []
    kept = consolidation.consolidate_plan(plan["id"], extractor=fake_extractor(seen))
    assert kept == {"group_facts": 2, "user_notes": 1, "suggestions": 1, "dropped": 5}

    group_notes = {i.value["text"] for i in store.search(notes.group_ns(plan["group_id"]), limit=10)}
    assert group_notes == {"Usually goes out on Friday evenings", "Loved Kinmont for quiet seafood"}
    assert [i.value["text"] for i in store.search(notes.user_ns(ALBERTO), limit=10)] == ["Prefers quiet places on weeknights"]
    assert store.search(notes.user_ns(BESTE), limit=10) == []

    with session_scope() as s:
        sugs = s.scalars(select(MemorySuggestion).where(MemorySuggestion.plan_id == uuid.UUID(plan["id"]))).all()
        assert [(x.user_id, x.field, x.value, x.status) for x in sugs] == [(uuid.UUID(BESTE), "cuisines_like", "Korean", "pending")]
        prefs = s.get(UserPreferences, uuid.UUID(BESTE))
        assert "Korean" not in (prefs.cuisines_like or [])                                       # profile untouched until she taps
        group = s.get(Group, plan["group_id"])
        assert group.summary.startswith("A pair who go out on Fridays") and group.last_meetup_at.year == 2026


def test_the_extractor_only_sees_people_who_are_in_and_what_they_said(plan, store):
    seen = []
    consolidation.consolidate_plan(plan["id"], extractor=fake_extractor(seen))
    ctx = seen[0]
    assert set(ctx["participants"]) == {"Alberto", "Beste"} and ctx["outing"]["venue"] == "Kinmont"
    assert ctx["declined_fields"]["Beste"] == ["dietary"]
    assert ALBERTO not in str(ctx) and BESTE not in str(ctx)                                    # names, never ids


def test_running_it_twice_does_not_repeat_notes_or_suggestions(plan, store):
    consolidation.consolidate_plan(plan["id"], extractor=fake_extractor([]))
    assert len(store.search(notes.group_ns(plan["group_id"]), limit=10)) == 2
    with session_scope() as s:
        assert s.query(MemorySuggestion).filter_by(plan_id=uuid.UUID(plan["id"])).count() == 1


def test_signals_are_refreshed_for_the_people_in_the_plan(plan, store, monkeypatch):
    from app.memory import signals
    refreshed = []
    monkeypatch.setattr(signals, "refresh_many", lambda ids: refreshed.extend(str(i) for i in ids))
    consolidation.consolidate_plan(plan["id"], extractor=fake_extractor([]))
    assert set(refreshed) == {ALBERTO, BESTE}


def test_declined_participants_are_never_used(plan, store):
    with session_scope() as s:
        s.get(PlanParticipant, s.scalar(select(PlanParticipant.id).where(
            PlanParticipant.plan_id == uuid.UUID(plan["id"]), PlanParticipant.user_id == uuid.UUID(BESTE)))).response_status = "declined"
    seen = []
    kept = consolidation.consolidate_plan(plan["id"], extractor=fake_extractor(seen))
    assert seen[0]["participants"] == ["Alberto"] and kept["suggestions"] == 0                  # Beste's candidate is dropped


def test_only_the_organizer_completes_a_booked_plan_and_learning_runs(plan, store, monkeypatch):
    from main import app
    client = TestClient(app)
    calls = []
    monkeypatch.setattr(consolidation, "llm_extractor", lambda ctx: (calls.append(ctx), Extraction())[1])
    url = f"/api/plans/{plan['id']}/complete"
    assert client.post(url, params={"user_id": BESTE}).status_code == 403
    assert client.post(f"/api/plans/{uuid.uuid4()}/complete", params={"user_id": ALBERTO}).status_code == 404
    done = client.post(url, params={"user_id": ALBERTO})
    assert done.status_code == 200 and done.json() == {"status": "completed", "learning": True}
    assert len(calls) == 1                                                                      # the background run happened
    with session_scope() as s:
        p = s.get(Plan, uuid.UUID(plan["id"]))
        assert p.status == "completed" and p.completed_at is not None
    assert client.post(url, params={"user_id": ALBERTO}).status_code == 409                    # only once
