"""The home screen's list of plans: real plans, only the person's own, not the finished ones."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues
from app.db.models import Plan, PlanParticipant
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid

ANU, MINHAE, BESTE = (str(sid("user", h)) for h in ("anu", "minhae", "beste"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def make(chat, people, days, venue, status="planning"):
    record_participants(chat, people[0], None, people)
    rank_venues.func(venues=[{"place_id": f"mp-{chat}", "name": venue, "address": "1 A St"}],
                     config={"configurable": {"user_id": people[0], "thread_id": chat}})
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.start_at = datetime.now(timezone.utc) + timedelta(days=days)
        plan.status = status
        return str(plan.id)


def test_a_person_sees_their_own_open_plans_soonest_first(client):
    later = make("mp-later", [ANU, MINHAE], 9, "Later Cafe")
    soon = make("mp-soon", [ANU, MINHAE, BESTE], 2, "Soon Bistro")
    make("mp-done", [ANU], 1, "Done Diner", status="completed")
    make("mp-cancelled", [ANU], 1, "Cancelled Cafe", status="cancelled")
    make("mp-theirs", [BESTE, MINHAE], 1, "Not Anus")

    plans = client.get("/api/me/plans", params={"user_id": ANU}).json()["plans"]
    assert [p["id"] for p in plans] == [soon, later]
    first = plans[0]
    # no votes yet: no place (it is never just the first-ranked one, 2026-11-02), and the name is who else is in it
    assert first["venue_name"] is None and first["place_status"] == "none" and first["options_count"] == 1
    assert first["name"] == "Plan with Beste & Minhae" and first["people"] == 3 and first["booked"] is False
    assert first["accepted"] == 1                                   # the organizer counts themselves in

    assert [p["name"] for p in client.get("/api/me/plans", params={"user_id": BESTE}).json()["plans"]][:2] == ["Plan with Minhae", "Plan with Anu & Minhae"]
    assert client.get("/api/me/plans", params={"user_id": "not-a-user"}).json() == {"plans": []}


def test_a_plan_made_outside_a_group_carries_its_shared_chat_both_people_can_open(client):
    """S22d: Anu invited to Minhae's plan from a private chat can open the plan chat from Home (and so can Minhae)."""
    plan = make("chat_mp_shared", [MINHAE, ANU], 3, "Shared Spot")
    solo = make("chat_mp_solo", [BESTE], 3, "Just Me")
    mine = {p["id"]: p for p in client.get("/api/me/plans", params={"user_id": MINHAE}).json()["plans"]}
    theirs = {p["id"]: p for p in client.get("/api/me/plans", params={"user_id": ANU}).json()["plans"]}
    chat = mine[plan]["plan_chat_id"]
    assert chat and mine[plan]["group_id"] is None and theirs[plan]["plan_chat_id"] == chat
    assert client.get(f"/api/conversations/{chat}/messages", params={"user_id": ANU}).status_code == 200     # she may read it
    assert any("invited Anu" in (m.get("text") or "") for m in
               client.get(f"/api/conversations/{chat}/messages", params={"user_id": ANU}).json()["messages"])
    beste = {p["id"]: p for p in client.get("/api/me/plans", params={"user_id": BESTE}).json()["plans"]}
    assert beste[solo]["plan_chat_id"] is None                                        # one person: no shared chat


def test_each_plan_says_whether_this_person_still_has_to_answer(client):
    """The Home chip "Your answer needed": the person's own answer, which changes when they answer."""
    plan = make("mp-answer", [MINHAE, BESTE], 4, "Answer Cafe")
    mine = lambda who: {p["id"]: p for p in client.get("/api/me/plans", params={"user_id": who}).json()["plans"]}[plan]
    assert mine(BESTE)["my_rsvp"] == "pending" and mine(MINHAE)["my_rsvp"] == "accepted"     # the organizer is in
    assert client.post(f"/api/plans/{plan}/rsvp", params={"user_id": BESTE}, json={"status": "accepted"}).status_code == 200
    assert mine(BESTE)["my_rsvp"] == "accepted" and mine(BESTE)["accepted"] == 2


def test_the_plans_tab_gets_every_plan_with_who_invited_you_and_who_is_in_it(client):
    """QA §5c: all current plans (Home keeps 5), the organizer, the people, and whether you voted."""
    ids = [make(f"mp-all-{i}", [MINHAE, BESTE], 10 + i, f"All Cafe {i}") for i in range(6)]
    home = client.get("/api/me/plans", params={"user_id": BESTE}).json()["plans"]
    tab = {p["id"]: p for p in client.get("/api/me/plans", params={"user_id": BESTE, "all": "true"}).json()["plans"]}
    assert len(home) == 5 and set(ids) <= set(tab)
    p = tab[ids[0]]
    assert p["is_organizer"] is False and p["organizer_name"] == "Minhae" and p["people_names"] == ["Minhae", "Beste"]
    assert p["i_voted"] is False and p["created_at"]
    theirs = {p["id"]: p for p in client.get("/api/me/plans", params={"user_id": MINHAE, "all": "true"}).json()["plans"]}
    assert theirs[ids[0]]["is_organizer"] is True
