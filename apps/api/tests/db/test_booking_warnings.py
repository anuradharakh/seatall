"""S21d gate: booking over the group is allowed, but the organizer is told first, and a yes to stale
warnings never books (no LLM needed; uses the real demo provider).

Run with local Postgres up:  make test-db
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import decisions
from app.agents.tools import book_reservation, rank_venues
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence import rsvp as rsvp_store
from app.persistence import votes
from app.persistence.plans import record_participants
from tests.db.confirm import confirm_flow, later
from tests.db.test_booking_sync import ALBERTO, BESTE, DAY, OTHER, VENUE, cfg

PHONE = "312-555-0101"


@pytest.fixture(scope="module", autouse=True)
def database_and_provider(seeded, provider):
    """The migrated, seeded database and the running booking service."""


def make_plan(chat):
    """Alberto (organizer) and Beste (pending), two ranked options, a day and time set."""
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    opts = {v["name"]: v["option_id"] for v in rank_venues.func(venues=[VENUE, OTHER], config=cfg(chat))["ranked_venues"]}
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.start_at = datetime.fromisoformat(f"{DAY}T18:30:00").replace(tzinfo=ZoneInfo("America/Chicago"))
        plan.party_size = 2
        return str(plan.id), opts


def propose(chat, option, config=None):
    return book_reservation.func(option_id=option, date=DAY, time_of_day="6:30pm", party_size=2, phone=PHONE,
                                 config=config or cfg(chat))


def test_the_summary_names_who_has_not_answered_and_the_decision_is_logged():
    plan, opts = make_plan("warn-1")
    out = propose("warn-1", opts["Sync Bistro"])
    assert out["reason"] == "needs_confirmation" and out["warnings"] == ["pending_rsvps"]
    assert "1 of 2 haven't answered yet (Beste)" in out["confirmation"]["summary"]

    (d,) = decisions.decisions(plan_id=plan, point="booking_guard")
    assert d["route"] == "needs_confirmation" and d["output"]["warnings"] == ["pending_rsvps:Beste"]


def test_a_yes_to_warnings_that_have_since_changed_starts_over():
    plan, opts = make_plan("warn-2")
    propose("warn-2", opts["Sync Bistro"])                         # proposal says Beste hasn't answered
    rsvp_store.set_rsvp(plan, BESTE, "accepted")                   # ... then Beste says yes

    again = propose("warn-2", opts["Sync Bistro"], config=later(cfg("warn-2")))   # the organizer's "yes"
    assert again["booked"] is False and again["reason"] == "needs_confirmation"    # not booked on the stale summary
    assert again["warnings"] == [] and "Heads up" not in again["confirmation"]["summary"]

    done = propose("warn-2", opts["Sync Bistro"], config=later(cfg("warn-2")))     # yes to the fresh one
    assert done["booked"] is True
    assert [d["route"] for d in decisions.decisions(plan_id=plan, point="booking_guard")] == \
        ["needs_confirmation", "needs_confirmation", "book"]


def test_booking_an_option_that_is_not_the_top_pick_warns_then_goes_ahead_on_a_yes():
    plan, opts = make_plan("warn-3")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    votes.cast_vote(plan, ALBERTO, opts["Second Choice"])
    votes.cast_vote(plan, BESTE, opts["Second Choice"])

    out = propose("warn-3", opts["Sync Bistro"])
    assert out["warnings"] == ["not_leading"]
    assert "isn't the group's top pick: most votes went to Second Choice" in out["confirmation"]["summary"]

    done = confirm_flow(book_reservation, cfg("warn-3"), option_id=opts["Sync Bistro"], date=DAY,
                        time_of_day="6:30pm", party_size=2, phone=PHONE)
    assert done["booked"] is True                                   # advisory votes: the organizer decides


def test_the_book_button_preview_shows_the_same_warnings():
    plan, opts = make_plan("warn-4")
    client = TestClient(__import__("main").app)
    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO},
                    json={"option_id": opts["Sync Bistro"], "phone": PHONE})
    assert r.status_code == 200 and "haven't answered yet (Beste)" in r.json()["confirmation"]["summary"]
