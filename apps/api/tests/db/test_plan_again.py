""""Plan it again" on a past plan: SeatAll's line comes from the plan record (place, weekday, time, party size), or
"You never settled on a place" with the places people voted on; a group plan's line is posted in the group chat and
anyone's yes starts it, a plan with no group goes to the person's private chat; nothing is booked or created; only
someone in the plan, only once it is past and not cancelled. A past plan is never a chat's default plan any more, so
the new plan doesn't reopen the old draft (a fake agent; no model).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from zoneinfo import ZoneInfo

from app.chat import again, agent_runner, yes_gate
from app.db.models import Booking, Message, Plan, PlanOption
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence import votes
from app.social import service as social
from scripts.seed import sid

BESTE, ANU, ALBERTO = (str(sid("user", h)) for h in ("beste", "anu", "alberto"))
CHICAGO = ZoneInfo("America/Chicago")


def _last_thursday_630():
    d = datetime.now(CHICAGO) - timedelta(days=7)
    d -= timedelta(days=(d.weekday() - 3) % 7)
    return d.replace(hour=18, minute=30, second=0, microsecond=0)


def make_plan(chat, members, group_id=None, places=("Aba", "Beatrix", "The Dearborn")):
    plan_store.record_participants(chat, BESTE, group_id, members)
    pid = plan_store.current_plan_id(chat)
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        plan.start_at = datetime.now(timezone.utc) + timedelta(days=2)
        plan_store.save_options(s, plan, [{"place_id": f"again-{n.lower().replace(' ', '-')}", "name": n,
                                           "group_match_score": 80, "match_reasons": []} for n in places])
    return pid


def option_id(pid, name):
    with session_scope() as s:
        return str(s.scalar(select(PlanOption.id).where(PlanOption.plan_id == uuid.UUID(pid), PlanOption.name == name)))


def book(pid, name, party=2):
    """A confirmed table last Thursday at 6:30 (written straight in: no booking service)."""
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        start = _last_thursday_630()
        plan.start_at, plan.status, plan.selected_option_id = start, "booked", uuid.UUID(option_id(pid, name))
        s.add(Booking(plan_id=plan.id, option_id=plan.selected_option_id, booked_by=uuid.UUID(BESTE), status="confirmed",
                      start_at=start, party_size=party, booking_phone_e164="+13125550100",
                      idempotency_key=f"again-{uuid.uuid4().hex}", confirmation_number="SA-TEST01"))


def move_to(pid, when):
    with session_scope() as s:
        s.get(Plan, uuid.UUID(pid)).start_at = when


@pytest.fixture
def client(seeded):
    return TestClient(__import__("main").app)


def test_a_booked_plan_with_no_group_goes_to_your_private_chat(client):
    pid = make_plan(f"again-{uuid.uuid4().hex[:6]}", [BESTE, ANU])
    book(pid, "Aba")
    r = client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE})
    assert r.status_code == 200, r.text
    assert r.json() == {"where": "private", "conversation_id": None,
                        "line": "Last time you did Aba for 2 on a Thursday at 6:30. Want me to find a table for the next few Thursdays?"}
    message, line = again.private_message(pid, BESTE, "yes please")
    assert line == r.json()["line"] and message.startswith("yes please\n\n(You had just asked: \"Last time you did Aba")
    assert "Yes, plan it again with Anu: Aba for 2 on a Thursday at 6:30, like last time." in message
    with session_scope() as s:                                         # nothing booked or created
        assert s.scalar(select(func.count()).select_from(Booking).where(Booking.plan_id == uuid.UUID(pid))) == 1


def test_never_settled_offers_to_pick_up_with_the_places_people_voted_on(client):
    pid = make_plan(f"again-{uuid.uuid4().hex[:6]}", [BESTE, ANU])
    votes.cast_vote(pid, BESTE, option_id(pid, "Beatrix"))
    votes.cast_vote(pid, ANU, option_id(pid, "Beatrix"))
    move_to(pid, _last_thursday_630() + timedelta(hours=1, minutes=30))
    r = client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE}).json()
    assert r["line"] == "You never settled on a place — want me to pick up where you left off?"
    message, _ = again.private_message(pid, BESTE, "yes")
    assert "start a new plan with Anu. It was for a Thursday at 8." in message
    assert "We were choosing between Aba, Beatrix (2 votes) and The Dearborn; check those places first." in message


def test_only_people_in_the_plan_and_only_once_it_has_passed(client):
    pid = make_plan(f"again-{uuid.uuid4().hex[:6]}", [BESTE, ANU])
    assert client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE}).status_code == 422     # still to come
    book(pid, "Aba")
    assert client.post(f"/api/plans/{pid}/again", params={"user_id": ALBERTO}).status_code == 403   # not in it
    with session_scope() as s:
        s.get(Plan, uuid.UUID(pid)).status = "cancelled"
    assert client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE}).status_code == 422     # cancelled
    assert again.private_message(pid, BESTE, "yes") == ("yes", None)                                 # words alone


def test_a_group_plan_is_offered_in_the_group_chat_and_anyones_yes_starts_it(client, monkeypatch):
    runs = []
    monkeypatch.setattr(agent_runner, "run_for_message", lambda conv, user, text, tz=None, mid=None: runs.append((user, text)))
    monkeypatch.setattr(yes_gate, "_jev", lambda: None)
    group = social.create_group(BESTE, f"Again test {uuid.uuid4().hex[:6]}", [ANU])
    pid = make_plan(group["conversation_id"], [BESTE, ANU], group["id"])
    book(pid, "Aba", party=3)
    r = client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE}).json()
    assert r["where"] == "group" and r["conversation_id"] == group["conversation_id"]
    client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE})        # a second tap while it waits: no repeat
    with session_scope() as s:
        lines = list(s.scalars(select(Message.text).where(Message.conversation_id == uuid.UUID(group["conversation_id"]),
                                                          Message.sender_type == "agent")))
    assert lines == ["Last time you did Aba for 3 on a Thursday at 6:30. Want me to find a table for the next few Thursdays?"]
    assert plan_store.current_plan_id(group["conversation_id"]) is None    # the past plan is not the chat's plan any more
    client.post(f"/api/conversations/{group['conversation_id']}/messages", params={"user_id": ANU}, json={"text": "yes!"})
    assert runs == [(ANU, "Yes, plan it again for the group: Aba for 3 on a Thursday at 6:30, like last time. "
                          "Find a table for one of the next few Thursdays.")]                 # Anu starts it
    client.post(f"/api/conversations/{group['conversation_id']}/messages", params={"user_id": BESTE}, json={"text": "yes"})
    assert len(runs) == 1                                                                     # taken once


def test_an_at_seatall_reply_gets_the_line_as_context(client, monkeypatch):
    runs = []
    monkeypatch.setattr(agent_runner, "run_for_message", lambda conv, user, text, tz=None, mid=None: runs.append((user, text)))
    group = social.create_group(BESTE, f"Again test {uuid.uuid4().hex[:6]}", [ANU])
    pid = make_plan(group["conversation_id"], [BESTE, ANU], group["id"])
    book(pid, "Aba")
    client.post(f"/api/plans/{pid}/again", params={"user_id": BESTE})
    client.post(f"/api/conversations/{group['conversation_id']}/messages", params={"user_id": ANU},
                json={"text": "@SeatAll yes but a Friday"})
    assert runs[0][0] == ANU and runs[0][1].startswith("@SeatAll yes but a Friday\n\n(You had just said in this chat: \"Last time")
