"""Book "it" = the group's pick: the agent never has to ask "which one?" after everyone voted (no LLM).

Replays the report: both voted GEMINI with the buttons, "@SeatAll go ahead and book it" got "Which one would you like
to book?", and the conversation never moved on to a day and time.
Run with local Postgres up:  make test-db
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agents import plan_context
from app.agents.tools import book_reservation, rank_venues
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence import rsvp as rsvp_store
from app.persistence import votes
from app.persistence.plans import record_participants
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
VENUES = [{"place_id": "bp-a", "name": "Alpha", "address": "1 A St", "rating": 4.6},
          {"place_id": "bp-b", "name": "Gemini", "address": "2 B St", "rating": 4.4}]


def _cfg(chat):
    return {"configurable": {"user_id": ALBERTO, "thread_id": chat}}


def _plan(chat, picks):
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    opts = {v["name"]: v["option_id"] for v in rank_venues.func(venues=VENUES, config=_cfg(chat))["ranked_venues"]}
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))
    rsvp_store.set_rsvp(plan_id, BESTE, "accepted")
    for user, name in picks:
        votes.cast_vote(plan_id, user, opts[name])
    return plan_id, opts


def test_after_everyone_voted_the_plan_block_names_the_pick(seeded):
    _plan("pick-1", [(ALBERTO, "Gemini"), (BESTE, "Gemini")])
    block = plan_context.build("pick-1", None, ALBERTO)
    assert "- Votes: everyone has voted (2 of 2); the group's pick is Gemini" in block and "don't ask which" in block


def test_book_it_uses_the_pick_and_with_no_time_says_to_check_availability(seeded):
    _plan("pick-2", [(ALBERTO, "Gemini"), (BESTE, "Gemini")])
    out = book_reservation.func(config=_cfg("pick-2"), phone="312-555-0101")          # "go ahead and book it"
    assert out["reason"] == "missing_required_slots" and "date" in out["missing"]      # not "which one?"
    assert "check_availability" in out["next"] and "ask the group which day and time" in out["next"]


def test_a_tie_asks_which_of_the_tied_options_and_no_votes_asks_too(seeded):
    _plan("pick-3", [(ALBERTO, "Alpha"), (BESTE, "Gemini")])
    tie = book_reservation.func(config=_cfg("pick-3"), phone="312-555-0101")
    assert tie["reason"] == "needs_option" and set(tie["options_tied"]) == {"Alpha", "Gemini"}
    _plan("pick-4", [])
    none = book_reservation.func(config=_cfg("pick-4"), phone="312-555-0101")
    assert none["reason"] == "needs_option" and "Nobody has voted" in none["message"]


def test_the_plans_own_day_and_time_are_used_when_set(seeded):
    plan_id, _ = _plan("pick-5", [(ALBERTO, "Gemini"), (BESTE, "Gemini")])
    with session_scope() as s:
        plan = s.get(Plan, __import__("uuid").UUID(plan_id))
        plan.start_at = datetime.now(timezone.utc) + timedelta(days=2)
    out = book_reservation.func(config=_cfg("pick-5"), phone="312-555-0101")
    assert out.get("reason") != "missing_required_slots"          # it got past "which day and time?" on its own
