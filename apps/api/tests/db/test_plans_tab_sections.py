"""The Plans tab's sections (decided 2026-11-02): a plan someone else put you in is an invitation until you open it
(its plan screen, its plan chat, or the group chat it was started in), then a draft until it's decided (the table is
booked, or an event was picked and the plan has a time). `seen` and `decided` come with each plan in /api/me/plans;
migration 0012 counts the organizer and anyone who already answered as having seen it.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db.models import Booking, Plan, PlanOption, PlanParticipant
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid
from tests.db.test_usual_times_migration import _cfg

ALBERTO, BESTE, MINHAE = (str(sid("user", h)) for h in ("alberto", "beste", "minhae"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def mine(client, user, plan_id):
    plans = client.get("/api/me/plans", params={"user_id": user, "all": "true"}).json()["plans"]
    return next(p for p in plans if p["id"] == plan_id)


def private_plan(chat):
    """Alberto plans with Beste from his private chat: a plan with its own shared chat."""
    out = record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == chat))), out["plan_chat_id"]


def test_the_organizer_has_seen_it_and_an_invitee_has_not_until_the_plan_screen(client):
    plan, _ = private_plan("seen-screen")
    assert mine(client, ALBERTO, plan)["seen"] is True                     # your own plan is never an invitation
    assert mine(client, BESTE, plan)["seen"] is False                      # an invitation for Beste
    assert client.get(f"/api/plans/{plan}", params={"user_id": BESTE}).status_code == 200
    assert mine(client, BESTE, plan)["seen"] is True                       # opened: a draft from now on
    assert mine(client, BESTE, plan)["my_rsvp"] == "pending"               # opening is not answering


def test_reading_the_plan_chat_opens_it(client):
    plan, chat = private_plan("seen-chat")
    assert chat and mine(client, BESTE, plan)["seen"] is False
    assert client.post(f"/api/conversations/{chat}/read", params={"user_id": BESTE}).status_code == 200
    assert mine(client, BESTE, plan)["seen"] is True


def test_reading_the_group_chat_opens_the_groups_plans(client):
    client.post("/api/me/friends", params={"user_id": ALBERTO}, json={"handle": "minhae"})
    g = client.post("/api/groups", params={"user_id": ALBERTO}, json={"name": "Seen Group", "member_ids": [BESTE, MINHAE]}).json()
    record_participants(g["conversation_id"], ALBERTO, g["id"], [ALBERTO, BESTE, MINHAE])
    with session_scope() as s:
        plan = str(s.scalar(select(Plan.id).where(Plan.group_id == uuid.UUID(g["id"]))))
    assert mine(client, BESTE, plan)["seen"] is False and mine(client, MINHAE, plan)["seen"] is False
    client.post(f"/api/conversations/{g['conversation_id']}/read", params={"user_id": BESTE})
    assert mine(client, BESTE, plan)["seen"] is True
    assert mine(client, MINHAE, plan)["seen"] is False                     # only the person who read it


def _option(s, plan_id, source, name):
    opt = PlanOption(plan_id=uuid.UUID(plan_id), source=source, external_id=f"{source}-{name}", name=name, rank=1,
                     match_score=90, snapshot={"name": name})
    s.add(opt)
    s.flush()
    return opt


def test_decided_means_booked_or_an_event_picked_with_a_time(client):
    plan, _ = private_plan("decided-1")
    soon = datetime.now(timezone.utc) + timedelta(days=3)
    with session_scope() as s:
        _option(s, plan, "google_places", "Alpha")
        s.get(Plan, uuid.UUID(plan)).start_at = soon
    assert mine(client, ALBERTO, plan)["decided"] is False                # a time and places to vote on: still a draft

    with session_scope() as s:
        opt = _option(s, plan, "google_places", "Beta")
        s.add(Booking(plan_id=uuid.UUID(plan), option_id=opt.id, booked_by=uuid.UUID(ALBERTO), status="confirmed",
                      start_at=soon, party_size=2, booking_phone_e164="+13125550101", confirmation_number="SA-TEST",
                      idempotency_key=f"test-{plan}"))
    assert mine(client, ALBERTO, plan)["decided"] is True                  # booked

    event_plan, _ = private_plan("decided-2")
    with session_scope() as s:
        _option(s, event_plan, "events", "Jazz night")
    assert mine(client, ALBERTO, event_plan)["decided"] is False           # an event, but no time yet
    with session_scope() as s:
        s.get(Plan, uuid.UUID(event_plan)).start_at = soon
    assert mine(client, ALBERTO, event_plan)["decided"] is True


def test_the_migration_counts_the_organizer_and_answered_people_as_seen(seeded):
    eng = seeded[0]
    plan, _ = private_plan("seen-migration")
    with session_scope() as s:
        s.execute(text("UPDATE plan_participants SET response_status = 'accepted', responded_at = now() "
                       "WHERE plan_id = :p AND user_id = :u"), {"p": plan, "u": BESTE})
    command.downgrade(_cfg(), "0011_usual_times_per_day")
    command.upgrade(_cfg(), "head")
    with eng.connect() as c:
        rows = dict(c.execute(text("SELECT user_id::text, seen_at IS NOT NULL FROM plan_participants WHERE plan_id = :p"),
                              {"p": plan}).all())
    assert rows == {ALBERTO: True, BESTE: True}

    other, _ = private_plan("seen-migration-2")                             # Beste still pending: stays unseen
    command.downgrade(_cfg(), "0011_usual_times_per_day")
    command.upgrade(_cfg(), "head")
    with session_scope() as s:
        seen = s.scalar(select(PlanParticipant.seen_at).where(PlanParticipant.plan_id == uuid.UUID(other),
                                                              PlanParticipant.user_id == uuid.UUID(BESTE)))
    assert seen is None


def _age(plan_id, days):
    """Make the plan and its messages look `days` old (nobody has touched it since)."""
    with session_scope() as s:
        s.execute(text("UPDATE plans SET updated_at = now() - make_interval(days => :d) WHERE id = :p"), {"d": days, "p": plan_id})
        s.execute(text("UPDATE messages SET created_at = now() - make_interval(days => :d) WHERE plan_id = :p "
                       "OR conversation_id IN (SELECT id FROM conversations WHERE plan_id = :p)"), {"d": days, "p": plan_id})


def home(client, user):
    return [p["id"] for p in client.get("/api/me/plans", params={"user_id": user}).json()["plans"]]


def test_a_plan_nobody_moves_for_two_weeks_is_folded_away_not_cancelled(client):
    plan, chat = private_plan("stale-1")
    _age(plan, 15)
    assert mine(client, ALBERTO, plan)["stale"] is True                    # still listed for the Plans tab, marked
    assert plan not in home(client, ALBERTO)                                # left off Home
    with session_scope() as s:
        assert s.get(Plan, uuid.UUID(plan)).status in ("draft", "planning")  # never cancelled

    client.post(f"/api/conversations/{chat}/messages", params={"user_id": BESTE}, json={"text": "still on?"})
    assert mine(client, ALBERTO, plan)["stale"] is False                   # a new message brings it back
    assert plan in home(client, ALBERTO)


def test_a_plan_with_a_time_or_a_recent_change_is_never_stale(client):
    timed, _ = private_plan("stale-2")
    _age(timed, 30)
    with session_scope() as s:
        s.execute(text("UPDATE plans SET start_at = now() + interval '5 days' WHERE id = :p"), {"p": timed})
        s.execute(text("UPDATE plans SET updated_at = now() - interval '30 days' WHERE id = :p"), {"p": timed})
    assert mine(client, ALBERTO, timed)["stale"] is False                  # it has a time
    fresh, _ = private_plan("stale-3")
    _age(fresh, 13)
    assert mine(client, ALBERTO, fresh)["stale"] is False                  # under two weeks


def test_deleting_a_draft_cancels_it_for_everyone_and_clears_its_chats(client):
    plan, chat = private_plan("delete-1")
    convs = lambda user: {c.get("plan_id") for c in client.get("/api/me/conversations", params={"user_id": user}).json()["conversations"]}
    assert plan in convs(BESTE)
    assert client.post(f"/api/plans/{plan}/cancel-plan", params={"user_id": BESTE}, json={}).status_code == 403   # organizer only
    r = client.post(f"/api/plans/{plan}/cancel-plan", params={"user_id": ALBERTO}, json={})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert plan not in convs(ALBERTO) and plan not in convs(BESTE)          # its chat leaves Messages for both
    assert all(p["id"] != plan for p in client.get("/api/me/plans", params={"user_id": BESTE, "all": "true"}).json()["plans"])
    with session_scope() as s:
        from app.db.models import Message
        lines = list(s.scalars(select(Message.text).where(Message.conversation_id == uuid.UUID(chat), Message.sender_type == "system")))
    assert "Alberto deleted this draft." in lines                           # a draft is deleted, not called off
