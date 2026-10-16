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
    assert out["needs_confirmation"] is True and "this very turn" in out["message"]


def test_a_reply_that_is_not_a_clear_yes_confirms_nothing(plan):
    for words in ("hmm let me think", "yes but 8pm please", "what's the fee?", ""):
        out = gate(plan, run=run_ctx(words))
        assert out["needs_confirmation"] is True and "clear yes" in out["message"], words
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
