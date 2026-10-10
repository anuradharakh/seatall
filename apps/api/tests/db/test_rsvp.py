"""S15a gate: RSVP, and what a decline changes (no LLM needed).

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues, resolve_participants, set_my_rsvp
from app.db.models import Message, Notification, Plan, PlanParticipant, PlanVote
from app.db.session import session_scope
from app.persistence.votes import cast_vote
from scripts.seed import sid

ALBERTO, DIEGO = str(sid("user", "alberto")), str(sid("user", "diego"))
CHAT = str(sid("group-chat", "dinner_duo"))
VENUES = [{"place_id": "r-a", "name": "Alpha", "address": "1 A St", "rating": 4.6},
          {"place_id": "r-b", "name": "Beta", "address": "2 B St", "rating": 4.2}]


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def plan(seeded):
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}
    resolve_participants.func(config=cfg, people_text="")
    option = rank_venues.func(venues=VENUES, config=cfg)["ranked_venues"][0]["option_id"]
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        friend = s.scalar(select(PlanParticipant.user_id).where(PlanParticipant.plan_id == p.id, PlanParticipant.is_organizer.is_(False)))
        return {"id": str(p.id), "friend": str(friend), "option": option}


def rsvp(client, plan, user, status):
    return client.post(f"/api/plans/{plan['id']}/rsvp", params={"user_id": user}, json={"status": status})


def status_of(plan, user):
    with session_scope() as s:
        return s.scalar(select(PlanParticipant.response_status).where(
            PlanParticipant.plan_id == uuid.UUID(plan["id"]), PlanParticipant.user_id == uuid.UUID(user)))


def test_going_is_recorded_with_a_tally_an_alert_for_the_organizer_and_a_chat_line(client, plan):
    r = rsvp(client, plan, plan["friend"], "accepted")
    assert r.status_code == 200
    assert r.json() == {"status": "accepted", "counts": {"pending": 0, "accepted": 2, "declined": 0}}   # the organizer starts accepted
    with session_scope() as s:
        alerts = s.scalars(select(Notification).where(Notification.plan_id == uuid.UUID(plan["id"]), Notification.type == "rsvp_changed")).all()
        assert [str(a.user_id) for a in alerts] == [ALBERTO] and "is going" in alerts[0].body       # only the organizer, not the person
        lines = s.scalars(select(Message).where(Message.plan_id == uuid.UUID(plan["id"]), Message.sender_type == "system")).all()
        assert any("is going" in m.text for m in lines)
    assert rsvp(client, plan, plan["friend"], "accepted").status_code == 200                       # same answer again
    with session_scope() as s:
        assert s.query(Notification).filter_by(plan_id=uuid.UUID(plan["id"]), type="rsvp_changed").count() == 1   # no repeat alert


def test_the_plan_view_shows_my_rsvp(client, plan):
    view = client.get(f"/api/plans/{plan['id']}", params={"user_id": plan["friend"]}).json()
    assert view["my_rsvp"] == "accepted"
    assert [(p["is_organizer"], p["response_status"]) for p in view["participants"]] == [(True, "accepted"), (False, "accepted")]


def test_declining_removes_the_vote_and_the_person_stays_on_the_plan(client, plan):
    cast_vote(plan["id"], plan["friend"], plan["option"])
    cast_vote(plan["id"], ALBERTO, plan["option"])
    assert rsvp(client, plan, plan["friend"], "declined").json()["counts"] == {"pending": 0, "accepted": 1, "declined": 1}
    with session_scope() as s:
        assert s.query(PlanVote).filter_by(plan_id=uuid.UUID(plan["id"])).count() == 1             # only Alberto's vote is left
    assert status_of(plan, plan["friend"]) == "declined"
    assert client.post(f"/api/plans/{plan['id']}/votes", params={"user_id": plan["friend"]}, json={"option_id": plan["option"]}).status_code == 403


def test_a_declined_member_no_longer_shapes_planning_and_stays_declined(client, plan):
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}
    out = resolve_participants.func(config=cfg, people_text="")
    assert plan["friend"] not in out["member_ids"] and out["member_count"] == 1
    assert status_of(plan, plan["friend"]) == "declined"                                           # resolving again did not drop or reset them


def test_changing_your_mind_and_the_rules(client, plan):
    assert rsvp(client, plan, plan["friend"], "pending").status_code == 200
    assert status_of(plan, plan["friend"]) == "pending"
    assert rsvp(client, plan, plan["friend"], "maybe").status_code == 422
    assert rsvp(client, plan, DIEGO, "accepted").status_code == 403                                # not in the plan
    assert rsvp(client, plan, ALBERTO, "declined").status_code == 409                              # the organizer must hand over first
    assert client.post(f"/api/plans/{uuid.uuid4()}/rsvp", params={"user_id": ALBERTO}, json={"status": "accepted"}).status_code == 404


def test_the_chat_tool_records_the_speakers_answer(client, plan):
    cfg = {"configurable": {"user_id": plan["friend"], "thread_id": CHAT}}
    assert set_my_rsvp.func(status="accepted", config=cfg)["saved"] is True
    assert status_of(plan, plan["friend"]) == "accepted"
    assert set_my_rsvp.func(status="accepted", config={"configurable": {"user_id": ALBERTO, "thread_id": "no-plan-here"}})["saved"] is False


def test_a_cancelled_plan_cannot_be_answered(client, plan):
    with session_scope() as s:
        s.get(Plan, uuid.UUID(plan["id"])).status = "cancelled"
    assert rsvp(client, plan, plan["friend"], "declined").status_code == 409
