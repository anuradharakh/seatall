"""A4: friends agreeing on an outing in a group chat (no @SeatAll) get ONE offer to start a plan; anyone's yes starts it
and they organize; no offer while something is planned, for a request to SeatAll, or twice in a week (a fake Jev, a
fake idea, a fake agent; no model).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.chat import agent_runner, gate, offer, yes_gate
from app.db.models import ActivityEvent, Message
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.social import service as social
from scripts.seed import sid

BESTE, ALBERTO, MINHAE = (str(sid("user", h)) for h in ("beste", "alberto", "minhae"))


class FakeJev:
    """The speak gate: only "find us" is for SeatAll. The offer question: "let's" is friends agreeing on an outing."""

    def noul(self, state, instructions):
        m = state["message"].lower()
        if instructions == gate.QUESTION:
            return (0.9 if "find us" in m else 0.1), "jev-test"
        return (0.9 if "let's" in m else 0.1), "jev-test"


@pytest.fixture
def chat(seeded, monkeypatch):
    jev = FakeJev()
    monkeypatch.setattr(gate, "_jev", lambda: jev)
    monkeypatch.setattr(yes_gate, "_jev", lambda: None)
    monkeypatch.setattr(offer, "short_idea", lambda text, recent: "bowling on saturday")
    runs = []
    monkeypatch.setattr(agent_runner, "run_for_message", lambda conv, user, text, tz=None, mid=None: runs.append((user, text)))
    social.add_friend(BESTE, handle="minhae")
    group = social.create_group(BESTE, f"Offer test {uuid.uuid4().hex[:6]}", [ALBERTO, MINHAE])
    return {"conv": group["conversation_id"], "group": group["id"], "runs": runs,
            "client": TestClient(__import__("main").app)}


def _say(chat, who, text):
    r = chat["client"].post(f"/api/conversations/{chat['conv']}/messages", params={"user_id": who}, json={"text": text})
    assert r.status_code == 200, r.text


def _seatall_lines(chat):
    with session_scope() as s:
        return list(s.scalars(select(Message.text).where(Message.conversation_id == uuid.UUID(chat["conv"]),
                                                         Message.sender_type == "agent").order_by(Message.id)))


def test_friends_agreeing_get_one_offer_and_anyones_yes_starts_it(chat):
    _say(chat, ALBERTO, "let's go bowling saturday!")
    assert _seatall_lines(chat) == ["Want me to start a plan for bowling on saturday? Just say yes."]
    assert chat["runs"] == []                                            # nothing created, no agent run
    _say(chat, MINHAE, "let's do it, so fun")                            # agreeing again: no second offer
    assert len(_seatall_lines(chat)) == 1
    _say(chat, BESTE, "yes")                                             # someone else says yes
    assert chat["runs"] == [(BESTE, "Yes, start a plan for the group: bowling on saturday")]   # she starts it
    _say(chat, ALBERTO, "yes")                                           # the offer is taken: not started twice
    assert len(chat["runs"]) == 1


def test_a_no_or_small_talk_does_nothing(chat):
    _say(chat, ALBERTO, "let's go bowling saturday!")
    _say(chat, BESTE, "nah not this week")
    _say(chat, MINHAE, "haha")
    assert chat["runs"] == [] and len(_seatall_lines(chat)) == 1


def test_a_request_to_seatall_is_answered_not_offered(chat):
    _say(chat, ALBERTO, "find us a bowling place saturday")
    assert chat["runs"] == [(ALBERTO, "find us a bowling place saturday")] and _seatall_lines(chat) == []


def test_no_offer_while_something_is_planned_or_within_a_week(chat):
    plan_store.record_participants(chat["conv"], BESTE, chat["group"], [BESTE, ALBERTO])
    _say(chat, ALBERTO, "let's go bowling saturday!")
    assert _seatall_lines(chat) == []                                   # a plan is open for the group
    with session_scope() as s:
        s.execute(delete(plan_store.Plan).where(plan_store.Plan.group_id == uuid.UUID(chat["group"])))
    _say(chat, ALBERTO, "let's go bowling saturday!")
    assert len(_seatall_lines(chat)) == 1
    with session_scope() as s:                                          # six days later: still quiet
        s.execute(update(ActivityEvent).where(ActivityEvent.type == offer.OFFERED,
                                              ActivityEvent.payload["conversation_id"].astext == chat["conv"])
                  .values(created_at=datetime.now(timezone.utc) - timedelta(days=6)))
    _say(chat, MINHAE, "let's do karaoke friday")
    assert len(_seatall_lines(chat)) == 1
    with session_scope() as s:                                          # eight days later: may offer again
        s.execute(update(ActivityEvent).where(ActivityEvent.type == offer.OFFERED)
                  .values(created_at=datetime.now(timezone.utc) - timedelta(days=8)))
    _say(chat, MINHAE, "let's do karaoke friday")
    assert len(_seatall_lines(chat)) == 2


def test_a_yes_after_the_window_starts_nothing(chat):
    _say(chat, ALBERTO, "let's go bowling saturday!")
    with session_scope() as s:
        s.execute(update(ActivityEvent).where(ActivityEvent.type == offer.OFFERED,
                                              ActivityEvent.payload["conversation_id"].astext == chat["conv"])
                  .values(created_at=datetime.now(timezone.utc) - timedelta(minutes=45)))
    _say(chat, BESTE, "yes")
    assert chat["runs"] == []
