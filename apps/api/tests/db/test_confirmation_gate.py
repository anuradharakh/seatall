"""The server decides whether a person really approved an action; the model's claim is not evidence.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.db.models import PendingAction
from app.db.session import session_scope
from app.persistence import confirmations as c
from app.persistence import plans as plan_store
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = "gate-chat"
PARAMS = {"option": "o-1", "date": "2026-10-16", "time": "18:30", "party_size": 4}
SUMMARY = "Book Alpha on Fri Oct 16 at 6:30 PM for 4."


def run_ctx(message=None, ago_ms=-5):
    """A run that starts (just) after every proposal made so far, with the person's message."""
    return {"started_at": datetime.now(timezone.utc) + timedelta(milliseconds=-ago_ms), "user_message": message}


@pytest.fixture(scope="module")
def plan(seeded):
    plan_store.record_participants(CHAT, ALBERTO, None, [ALBERTO, BESTE])
    return plan_store.current_plan_id(CHAT)


def pending(plan, status="pending"):
    with session_scope() as s:
        return list(s.scalars(select(PendingAction).where(PendingAction.plan_id == uuid.UUID(plan), PendingAction.status == status)))


def gate(plan, user=ALBERTO, kind="book", params=PARAMS, run=None):
    return c.gate(plan, user, kind, params, SUMMARY, run)


def test_the_first_call_only_proposes_even_if_the_person_already_said_yes_in_that_same_message(plan):
    out = gate(plan, run={"started_at": datetime.now(timezone.utc) - timedelta(seconds=1), "user_message": "yes, book it"})
    assert out["needs_confirmation"] is True and out["confirmation"]["summary"] == SUMMARY
    assert len(pending(plan)) == 1


def test_the_same_run_cannot_approve_its_own_proposal(plan):
    started = datetime.now(timezone.utc) - timedelta(seconds=5)        # a run that began BEFORE the proposal above
    out = gate(plan, run={"started_at": started, "user_message": "yes"})
    assert out["needs_confirmation"] is True and "Already proposed in this turn" in out["message"]
    # calling again in the same turn is marked as a repeat, and the next step is the reply, never another call
    # (the "same call then carries out…" wording looped set_plan_time 8 times, evals 2026-10-25/27)
    assert out["repeated"] is True and out["next_step"] == c.NEXT_REPLY
    assert "same call" not in out["next_step"] and out["next_step"].startswith("reply now")



def test_a_reply_that_is_not_a_clear_yes_confirms_nothing(plan):
    for words in ("hmm let me think", "yes but 8pm please", "what's the fee?", ""):
        out = gate(plan, run=run_ctx(words))
        assert out["needs_confirmation"] is True and "go-ahead" in out["message"], words
        assert "act on that change" in out["next_step"] and "never ask for" in out["next_step"].lower(), words
    assert len(pending(plan)) == 1                                       # still waiting, still the same proposal


def test_a_changed_detail_starts_over_and_the_old_proposal_dies(plan):
    changed = {**PARAMS, "time": "20:00"}
    out = gate(plan, params=changed, run=run_ctx("yes"))                 # the model quietly changed the time after the yes
    assert out["needs_confirmation"] is True                              # …so the yes does not carry over
    assert [p.params["time"] for p in pending(plan)] == ["20:00"]
    assert [p.params["time"] for p in pending(plan, "superseded")] == ["18:30"]
    assert gate(plan, params=PARAMS, run=run_ctx("yes"))["needs_confirmation"] is True    # and the old details need a new proposal


def test_a_different_person_cannot_use_someone_elses_proposal(plan):
    out = gate(plan, user=BESTE, params={**PARAMS, "time": "20:00"}, run=run_ctx("yes"))
    assert out["needs_confirmation"] is True                              # Beste gets her own proposal, not Alberto's approval
    assert {str(p.user_id) for p in pending(plan)} == {ALBERTO, BESTE}


def test_a_different_kind_of_action_is_a_different_proposal(plan):
    assert gate(plan, kind="cancel_plan", params={"with_booking": False}, run=run_ctx("yes"))["needs_confirmation"] is True
    assert gate(plan, kind="reschedule", params={"start": "2026-10-18T13:00:00-05:00"}, run=run_ctx("yes"))["needs_confirmation"] is True


def test_an_expired_proposal_is_not_honoured(plan):
    with session_scope() as s:
        for p in s.scalars(select(PendingAction).where(PendingAction.plan_id == uuid.UUID(plan), PendingAction.user_id == uuid.UUID(ALBERTO),
                                                       PendingAction.kind == "book", PendingAction.status == "pending")):
            p.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    out = gate(plan, params=PARAMS, run=run_ctx("yes"))                  # a clear yes, but to a proposal that ran out
    assert out["needs_confirmation"] is True and "expired" in out["message"]
    assert [p.params["time"] for p in pending(plan) if str(p.user_id) == ALBERTO and p.kind == "book"] == ["18:30"]   # a fresh one replaced it


def test_the_exact_proposal_confirmed_by_a_later_clear_yes_goes_ahead_exactly_once(plan):
    gate(plan, params={**PARAMS, "time": "21:30"}, run=run_ctx(None))                              # propose
    assert gate(plan, params={**PARAMS, "time": "21:30"}, run=run_ctx("yes, go ahead")) is None    # a later message says yes: proceed
    assert [p.params["time"] for p in pending(plan, "confirmed")] == ["21:30"]
    again = gate(plan, params={**PARAMS, "time": "21:30"}, run=run_ctx("yes, go ahead"))           # the same yes cannot be spent twice
    assert again["needs_confirmation"] is True


def test_without_a_run_nothing_can_ever_be_confirmed(plan):
    gate(plan, params={**PARAMS, "time": "17:00"}, run=None)
    assert gate(plan, params={**PARAMS, "time": "17:00"}, run=None)["needs_confirmation"] is True
    assert gate(plan, params={**PARAMS, "time": "17:00"}, run={"user_message": "yes"})["needs_confirmation"] is True   # no start time: not an earlier run


class _Jev:
    def __init__(self, p):
        self.p, self.asked = p, []

    def noul(self, state, instructions):
        self.asked.append(state["person_replied"])
        return self.p, "jev-fake"


def test_a_natural_yes_confirms_when_jev_agrees_and_jev_is_asked_once_per_run(plan, monkeypatch):
    from app.chat import yes_gate
    gate(plan, kind="hand_off", params={"to": BESTE}, run=run_ctx("hand it to Beste"))     # a fresh proposal
    jev = _Jev(0.95)
    monkeypatch.setattr(yes_gate, "_jev", lambda: jev)
    run = run_ctx("perfect, the 7pm one works")
    assert c.confirmed_proposal(plan, ALBERTO, "hand_off", run) == {"to": BESTE}
    assert gate(plan, kind="hand_off", params={"to": BESTE}, run=run) is None
    assert jev.asked == ["perfect, the 7pm one works"]                     # the tool's two checks share one call


def test_jev_never_overrules_the_hard_rules_or_a_low_score(plan, monkeypatch):
    from app.chat import yes_gate
    gate(plan, kind="hand_off", params={"to": BESTE}, run=run_ctx("hand it to Beste"))
    jev = _Jev(1.0)
    monkeypatch.setattr(yes_gate, "_jev", lambda: jev)
    for words in ("lol ok thanks", "perfect but 8pm", "okay I guess"):
        assert gate(plan, kind="hand_off", params={"to": BESTE}, run=run_ctx(words))["needs_confirmation"] is True
    assert jev.asked == []
    jev.p = 0.6
    assert gate(plan, kind="hand_off", params={"to": BESTE}, run=run_ctx("love it"))["needs_confirmation"] is True
    assert jev.asked == ["love it"]


def test_the_plan_block_shows_the_speaker_their_waiting_summary_and_nobody_else(plan):
    from app.agents import plan_context
    c.gate(plan, ALBERTO, "cancel_plan", {"plan": "x"}, "Cancel the plan for everyone.", run_ctx("cancel it"))
    mine = plan_context.build(CHAT, plan, ALBERTO)
    assert "Waiting for this person's go-ahead on: " in mine and "Cancel the plan for everyone." in mine
    assert SUMMARY in mine                     # the booking proposed earlier is still waiting too: both are listed
    assert "act on the change" in mine and 'type "yes"' in mine
    assert "Cancel the plan for everyone." not in plan_context.build(CHAT, plan, BESTE)
    with session_scope() as s:
        for p in s.scalars(select(PendingAction).where(PendingAction.plan_id == uuid.UUID(plan))):
            p.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert "Waiting for this person's go-ahead" not in plan_context.build(CHAT, plan, ALBERTO)


def test_a_new_proposal_says_the_reply_comes_next_not_another_call(plan):
    """(Last in this file: it leaves a pending proposal of another kind behind.)"""
    out = gate(plan, kind="cancel_plan", params={}, run=run_ctx("cancel it"))
    assert out["needs_confirmation"] is True and out["next_step"] == c.NEXT_REPLY and "repeated" not in out
