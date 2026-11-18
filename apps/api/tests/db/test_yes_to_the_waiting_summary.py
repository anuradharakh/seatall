"""A yes goes to the summary the person was shown (Beste, 2026-11-16: "I had to say book it multiple times").

- the yes carries out the waiting proposal in code, before the model runs (runner._carry_out_yes): the model used to
  have to call the tool again, and when it called another one nothing was booked;
- a yes to a booking whose warnings have only cleared since (people answered in between) books, a new warning asks
  again (confirmations._only_better);
- a person's own waiting summary takes their yes before a "Plan it again" line or a plan offer (chat/dispatch.py).

No LLM; uses the real demo provider. Run with local Postgres up:  make test-db
"""

import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agents import runner
from app.chat import agent_runner, dispatch, offer
from app.db.models import Booking, PendingAction, Plan
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence import rsvp as rsvp_store
from app.social import service as social
from tests.db.confirm import later
from tests.db.test_booking_sync import ALBERTO, BESTE
from tests.db.test_booking_warnings import make_plan, propose
from tests.db.test_plan_again import ANU, book as book_past, make_plan as make_past_plan


@pytest.fixture(scope="module", autouse=True)
def database_and_provider(seeded, provider):
    """The migrated, seeded database and the running booking service."""


def yes_run(chat, plan_id, message="yes", user=ALBERTO):
    """The config of the person's next message, as run_agent_stream builds it (the server chose the plan)."""
    time.sleep(0.02)
    config = later({"configurable": {"user_id": user, "thread_id": chat, "chat_id": chat}}, message)
    config["configurable"]["run"]["plan_id"] = plan_id
    return config


def booking_status(plan_id):
    with session_scope() as s:
        return s.scalar(select(Booking.status).where(Booking.plan_id == uuid.UUID(plan_id)))


def test_a_yes_books_the_waiting_summary_without_the_model():
    plan, opts = make_plan("yes-1")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    assert propose("yes-1", opts["Sync Bistro"])["reason"] == "needs_confirmation"
    config = yes_run("yes-1", plan, "yep do it")
    name, result, summary = runner._carry_out_yes(config, config["configurable"]["run"], ALBERTO, "yes-1")
    assert name == "book_reservation" and result["booked"] is True and summary.startswith("Book Sync Bistro")
    assert booking_status(plan) == "confirmed"


@pytest.mark.parametrize("message", ["no", "wait, make it 8pm", "lol ok thanks"])
def test_anything_but_a_yes_carries_out_nothing(message, monkeypatch):
    from app.chat import yes_gate
    monkeypatch.setattr(yes_gate, "_jev", lambda: None)          # the rules alone: no Jev in tests
    chat = f"yes-no-{uuid.uuid4().hex[:6]}"
    plan, opts = make_plan(chat)
    propose(chat, opts["Sync Bistro"])
    config = yes_run(chat, plan, message)
    assert runner._carry_out_yes(config, config["configurable"]["run"], ALBERTO, chat) is None
    assert booking_status(plan) is None


def test_someone_elses_yes_carries_out_nothing():
    plan, opts = make_plan("yes-2")
    propose("yes-2", opts["Sync Bistro"])                         # Alberto's proposal
    config = yes_run("yes-2", plan, "yes", user=BESTE)
    assert runner._carry_out_yes(config, config["configurable"]["run"], BESTE, "yes-2") is None
    assert booking_status(plan) is None


def test_an_expired_summary_carries_out_nothing():
    plan, opts = make_plan("yes-3")
    propose("yes-3", opts["Sync Bistro"])
    with session_scope() as s:
        for p in s.scalars(select(PendingAction).where(PendingAction.plan_id == uuid.UUID(plan))):
            p.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    config = yes_run("yes-3", plan)
    assert runner._carry_out_yes(config, config["configurable"]["run"], ALBERTO, "yes-3") is None
    assert booking_status(plan) is None


def test_a_yes_still_books_when_the_warnings_only_cleared():
    """The summary said Beste hadn't answered; she said she's in before Alberto's yes: it books, no second ask."""
    plan, opts = make_plan("yes-4")
    first = propose("yes-4", opts["Sync Bistro"])
    assert "haven't answered yet (Beste)" in first["confirmation"]["summary"]
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    time.sleep(0.02)
    assert propose("yes-4", opts["Sync Bistro"], config=later({"configurable": {"user_id": ALBERTO, "thread_id": "yes-4"}}))["booked"] is True


def test_a_new_warning_asks_again():
    """Someone joined after the summary and hasn't answered: that is new, so the yes isn't enough."""
    plan, opts = make_plan("yes-5")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    assert propose("yes-5", opts["Sync Bistro"])["warnings"] == []
    plan_store.record_participants("yes-5", ALBERTO, None, [ANU])
    time.sleep(0.02)
    again = propose("yes-5", opts["Sync Bistro"], config=later({"configurable": {"user_id": ALBERTO, "thread_id": "yes-5"}}))
    assert again["reason"] == "needs_confirmation" and "haven't answered yet (Anu)" in again["confirmation"]["summary"]


def test_your_own_waiting_summary_takes_your_yes_before_plan_it_again(seeded, monkeypatch):
    """A "Plan it again" line waits in the group chat (anyone's yes starts it), and Anu has a booking summary waiting
    in the chat's new plan: her "yes" is for the booking, not a new plan."""
    from fastapi.testclient import TestClient
    client = TestClient(__import__("main").app)
    group = social.create_group(BESTE, f"Yes test {uuid.uuid4().hex[:6]}", [ANU])
    conv = group["conversation_id"]
    past = make_past_plan(conv, [BESTE, ANU], group["id"])
    book_past(past, "Aba")
    client.post(f"/api/plans/{past}/again", params={"user_id": BESTE})
    plan_store.record_participants(conv, ANU, group["id"], [ANU, BESTE])     # this week's plan, Anu organizes
    new_plan = plan_store.current_plan_id(conv)
    assert new_plan and new_plan != past
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        s.add(PendingAction(plan_id=uuid.UUID(new_plan), user_id=uuid.UUID(ANU), kind="book", params={},
                            summary="Book Aba on Thursday at 6:30 PM for 2.", created_at=now,
                            expires_at=now + timedelta(minutes=10)))
    (fn, _), _ = dispatch.next_step(conv, ANU, {"text": "yes", "id": None, "mentions_agent": False}, "group", "America/Chicago")
    assert fn is not offer.accept
    (fn, _), _ = dispatch.next_step(conv, BESTE, {"text": "yes", "id": None, "mentions_agent": False}, "group", "America/Chicago")
    assert fn is offer.accept                      # Beste has nothing waiting: her yes still starts it


def test_a_plain_yes_to_your_waiting_summary_reaches_seatall_after_it_spoke_to_someone_else(monkeypatch):
    """SeatAll's latest message went to Minhae ("you're in!"); Beste's untagged "yes book it" to her booking summary
    still runs the agent, instead of waiting on the speak gate."""
    from app.chat import yes_gate
    monkeypatch.setattr(yes_gate, "_jev", lambda: None)
    plan, opts = make_plan("yes-6")
    propose("yes-6", opts["Sync Bistro"])
    time.sleep(0.02)
    assert agent_runner.yes_to_waiting("yes-6", ALBERTO, "yes book it") is True
    assert agent_runner.yes_to_waiting("yes-6", ALBERTO, "lol") is False
    assert agent_runner.yes_to_waiting("yes-6", BESTE, "yes") is False          # not her summary
