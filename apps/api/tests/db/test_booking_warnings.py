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
OTHER_PERSON = str(__import__("scripts.seed", fromlist=["sid"]).sid("user", "anu"))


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
        plan_id = str(plan.id)
    votes.cast_vote(plan_id, ALBERTO, opts["Sync Bistro"])        # the vote rule: one vote, the top choice
    return plan_id, opts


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


def test_a_yes_to_warnings_that_have_since_changed_starts_over_when_they_got_worse():
    """A warning that only cleared is not a change (tests/db/test_yes_to_the_waiting_summary.py, decided 2026-11-16);
    one about someone new is: the yes was to a summary that didn't say it."""
    plan, opts = make_plan("warn-2")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    propose("warn-2", opts["Sync Bistro"])                         # proposal: everyone has answered
    record_participants("warn-2", ALBERTO, None, [OTHER_PERSON])   # ... then someone joins, not answered yet

    again = propose("warn-2", opts["Sync Bistro"], config=later(cfg("warn-2")))   # the organizer's "yes"
    assert again["booked"] is False and again["reason"] == "needs_confirmation"    # not booked on the stale summary
    assert again["warnings"] == ["pending_rsvps"] and "Heads up" in again["confirmation"]["summary"]

    done = propose("warn-2", opts["Sync Bistro"], config=later(cfg("warn-2")))     # yes to the fresh one
    assert done["booked"] is True
    assert [d["route"] for d in decisions.decisions(plan_id=plan, point="booking_guard")] == \
        ["needs_confirmation", "needs_confirmation", "book"]


def test_only_the_top_choice_can_be_booked_and_a_tie_for_the_top_is_fine():
    """Beste, 2026-10-26: to book, the place needs at least one vote and must be the top choice (a tie for the top is
    fine). It used to warn and then book whatever the organizer picked."""
    plan, opts = make_plan("warn-3")
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    votes.cast_vote(plan, ALBERTO, opts["Second Choice"])
    votes.cast_vote(plan, BESTE, opts["Second Choice"])

    out = propose("warn-3", opts["Sync Bistro"])
    assert out["booked"] is False and out["reason"] == "not_top_choice" and out["top_choice"] == ["Second Choice"]

    votes.cast_vote(plan, ALBERTO, opts["Sync Bistro"])             # the organizer changes their vote: 1 and 1, a tie
    done = confirm_flow(book_reservation, cfg("warn-3"), option_id=opts["Sync Bistro"], date=DAY,
                        time_of_day="6:30pm", party_size=2, phone=PHONE)
    assert done["booked"] is True


def test_no_votes_means_no_booking_but_the_organizers_own_vote_is_enough():
    from app.db.models import PlanVote
    plan, opts = make_plan("warn-5")
    with session_scope() as s:                                       # take back the vote make_plan cast
        s.query(PlanVote).filter(PlanVote.plan_id == __import__("uuid").UUID(plan)).delete()
    out = propose("warn-5", opts["Sync Bistro"])
    assert out["booked"] is False and out["reason"] == "no_votes" and "the organizer too" in out["message"]
    votes.cast_vote(plan, ALBERTO, opts["Sync Bistro"])             # one vote, the organizer's own, nobody else's
    assert propose("warn-5", opts["Sync Bistro"])["reason"] == "needs_confirmation"


def test_the_book_button_preview_shows_the_same_warnings():
    plan, opts = make_plan("warn-4")
    client = TestClient(__import__("main").app)
    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO},
                    json={"option_id": opts["Sync Bistro"], "phone": PHONE})
    assert r.status_code == 200 and "haven't answered yet (Beste)" in r.json()["confirmation"]["summary"]
