"""S21e gate: event-driven nudges post once per plan state, respect the cooldown and cap, and can only read
(the message writer is faked here; no LLM needed).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agents import decisions, triggers
from app.agents.tools import rank_venues
from app.chat import agent_runner
from app.db.models import AgentTrigger, Message, Notification, Plan
from app.db.session import session_scope
from app.persistence import rsvp as rsvp_store
from app.persistence import votes
from app.persistence.plans import record_participants
from app.services import clock
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))     # organizer of every plan here
BESTE = str(sid("user", "beste"))
VENUES = [{"place_id": "t-a", "name": "Alpha", "address": "1 A St", "rating": 4.6},
          {"place_id": "t-b", "name": "Beta", "address": "2 B St", "rating": 4.2}]


def writer(plan, fire):
    return f"[{fire.kind}] {fire.event}", "fake-model"


@pytest.fixture(autouse=True)
def quiet_settings(seeded, monkeypatch):
    monkeypatch.setenv("SEATALL_TRIGGER_COOLDOWN_MINUTES", "120")
    monkeypatch.setenv("SEATALL_TRIGGER_MAX_PER_PLAN", "4")


def make_plan(chat):
    """Alberto and Beste (pending), two ranked options, in a plan thread of its own."""
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    opts = {v["name"]: v["option_id"] for v in rank_venues.func(
        venues=VENUES, config={"configurable": {"user_id": ALBERTO, "thread_id": chat}})["ranked_venues"]}
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == chat))), opts


def scan_for(plan_id, at=None):
    """One scanner pass (optionally at a fast-forwarded time); only this plan's posts."""
    if at is None:
        return [d for d in triggers.scan(writer) if d["plan_id"] == plan_id]
    with clock.frozen(at):
        return [d for d in triggers.scan(writer) if d["plan_id"] == plan_id]


def later(hours):
    return datetime.now(timezone.utc) + timedelta(hours=hours)


def test_everyone_answering_posts_one_agent_message_and_alerts_the_organizer():
    plan, _ = make_plan("trig-1")
    assert scan_for(plan) == []                                   # Beste hasn't answered: nothing to say yet
    rsvp_store.set_rsvp(plan, BESTE, "accepted")

    (done,) = scan_for(plan)
    assert done["kind"] == "all_responded" and done["model"] == "fake-model"
    with session_scope() as s:
        msg = s.get(Message, done["message_id"])
        assert msg.sender_type == "agent" and msg.reply_to_id is None and str(msg.plan_id) == plan
        alerts = list(s.scalars(select(Notification).where(Notification.plan_id == uuid.UUID(plan))))
        assert [(str(a.user_id), a.type) for a in alerts if a.type == "plan_updated"] == [(ALBERTO, "plan_updated")]
        (row,) = s.scalars(select(AgentTrigger).where(AgentTrigger.plan_id == uuid.UUID(plan)))
        assert (row.kind, row.fingerprint, row.message_id) == ("all_responded", "participants=2", done["message_id"])

    (d,) = decisions.decisions(plan_id=plan, point="trigger")
    assert d["route"] == "post" and d["model"] == "fake-model" and d["output"]["kind"] == "all_responded"
    assert scan_for(plan) == []                                   # same state again: never twice


def test_a_nudge_is_marked_with_its_trigger_kind_from_the_first_live_event():
    """UX v2 / B-V4: the chat draws SeatAll's own nudges dashed; the link is made with the message, so even the
    live event (loaded the moment the NOTIFY arrives) carries it. A plain agent reply has none."""
    from app.chat import events
    from app.persistence.messages import save_message

    plan, _ = make_plan("trig-kind")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    (done,) = scan_for(plan)
    _, live = events.load_event(done["message_id"])
    assert live["sender_type"] == "agent" and live["trigger_kind"] == "all_responded"

    with session_scope() as s:
        conv = str(s.get(Message, done["message_id"]).conversation_id)
    reply = save_message(conv, ALBERTO, "A plain reply.", sender_type="agent", plan_id=plan)
    by_id = {m["id"]: m for m in events.messages_after(ALBERTO, done["message_id"] - 1)}
    assert by_id[done["message_id"]]["trigger_kind"] == "all_responded"
    assert by_id[reply]["trigger_kind"] is None


def test_the_cooldown_holds_a_second_nudge_back_until_it_passes():
    plan, opts = make_plan("trig-2")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    assert [d["kind"] for d in scan_for(plan)] == ["all_responded"]

    votes.cast_vote(plan, ALBERTO, opts["Alpha"])
    votes.cast_vote(plan, BESTE, opts["Alpha"])
    assert scan_for(plan) == []                                   # a clear winner, but too soon after the last nudge
    assert scan_for(plan) == []
    routes = [d["route"] for d in decisions.decisions(plan_id=plan, point="trigger")]
    assert routes == ["post", "skip:cooldown"]                    # the skip is logged once, not on every pass

    (done,) = scan_for(plan, at=later(3))                         # fast-forward past the cooldown
    assert done["kind"] == "vote_winner" and "Alpha" in done["text"]
    with session_scope() as s:
        assert s.scalar(select(Notification.type).where(
            Notification.plan_id == uuid.UUID(plan), Notification.type == "ready_to_book")) == "ready_to_book"


def test_a_plan_never_gets_more_than_the_cap(monkeypatch):
    monkeypatch.setenv("SEATALL_TRIGGER_MAX_PER_PLAN", "1")
    monkeypatch.setenv("SEATALL_TRIGGER_COOLDOWN_MINUTES", "0")
    plan, opts = make_plan("trig-3")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    assert len(scan_for(plan)) == 1
    votes.cast_vote(plan, ALBERTO, opts["Beta"])
    votes.cast_vote(plan, BESTE, opts["Beta"])
    assert scan_for(plan, at=later(5)) == []
    assert decisions.decisions(plan_id=plan, point="trigger")[-1]["route"] == "skip:cap"


def test_someone_silent_for_a_day_is_reminded_and_only_they_get_the_alert():
    plan, _ = make_plan("trig-4")
    (done,) = scan_for(plan, at=later(25))
    assert done["kind"] == "pending_too_long"
    with session_scope() as s:
        alerts = s.execute(select(Notification.user_id, Notification.type).where(
            Notification.plan_id == uuid.UUID(plan), Notification.type == "reminder")).all()
        assert [(str(u), t) for u, t in alerts] == [(BESTE, "reminder")]


def test_an_unsettled_plan_starting_soon_is_flagged_to_everyone():
    plan, _ = make_plan("trig-5")
    with session_scope() as s:
        s.get(Plan, uuid.UUID(plan)).start_at = later(5)
    (done,) = scan_for(plan)
    assert done["kind"] == "start_approaching"
    with session_scope() as s:
        told = {str(u) for u in s.scalars(select(Notification.user_id).where(
            Notification.plan_id == uuid.UUID(plan), Notification.type == "reminder"))}
        assert told == {ALBERTO, BESTE}                           # everyone in the plan


def test_a_nudge_opens_no_answer_window():
    plan, _ = make_plan("trig-6")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    (done,) = scan_for(plan)
    with session_scope() as s:
        conv = str(s.get(Message, done["message_id"]).conversation_id)
    assert agent_runner.answers_agent_question(conv, BESTE, done["message_id"] + 1, "ok") is False


def test_the_trigger_agent_can_only_read():
    agent = triggers._trigger_agent()
    assert set(agent.nodes["tools"].bound.tools_by_name) == {"get_plan_status"}
    assert agent.checkpointer is None                              # a nudge never enters the plan's memory
