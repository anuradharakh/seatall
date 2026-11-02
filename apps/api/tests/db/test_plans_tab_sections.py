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
