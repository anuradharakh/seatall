"""S21b gate: get_plan_status reports the group decision from the tables, to plan members only (no LLM needed).

Run with local Postgres up:  make test-db
"""

import json

import pytest
from sqlalchemy import select

from app.agents import plan_status as ps
from app.agents.runner import _step_for_tool
from app.agents.tools import get_plan_status, rank_venues, resolve_participants
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence import rsvp as rsvp_store
from app.persistence import votes
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))     # organizer
BESTE = str(sid("user", "beste"))         # the other member of Dinner Duo
MAYA = str(sid("user", "maya"))           # not in this plan
CHAT = str(sid("group-chat", "dinner_duo"))
VENUES = [{"place_id": "s-a", "name": "Alpha", "address": "1 A St", "rating": 4.6},
          {"place_id": "s-b", "name": "Beta", "address": "2 B St", "rating": 4.2}]


def _cfg(user):
    return {"configurable": {"user_id": user, "thread_id": CHAT}}


@pytest.fixture(scope="module")
def plan(seeded):
    resolve_participants.func(config=_cfg(ALBERTO), people_text="")
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == CHAT)))


def test_a_new_plan_reports_its_people_and_what_is_missing(plan):
    out = get_plan_status.func(config=_cfg(ALBERTO))
    assert out["found"] and out["plan_id"] == plan and out["organizer"]
    assert out["rsvp"]["participants"] == 2 and out["rsvp"]["pending"] == len(out["rsvp"]["pending_names"])
    assert ps.NO_OPTIONS in out["blocks_booking"] and ps.NO_TIME in out["blocks_booking"]


def test_votes_and_rsvps_show_up_as_counts_and_a_leader(plan):
    opts = {v["name"]: v["option_id"] for v in rank_venues.func(venues=VENUES, config=_cfg(ALBERTO))["ranked_venues"]}
    rsvp_store.set_rsvp(plan, BESTE, "accepted")
    votes.cast_vote(plan, ALBERTO, opts["Alpha"])
    votes.cast_vote(plan, BESTE, opts["Beta"])

    out = get_plan_status.func(config=_cfg(BESTE))         # any member, not only the organizer
    assert out["rsvp"]["pending"] == 0 and ps.PENDING_RSVPS not in out["open_items"]
    assert out["votes"]["all_voted"] and out["votes"]["not_voted_names"] == []
    assert {o["name"] for o in out["votes"]["leading"]} == {"Alpha", "Beta"} and ps.VOTE_TIE in out["open_items"]

    votes.cast_vote(plan, BESTE, opts["Alpha"])             # Beste switches to Alpha: it leads alone
    out = get_plan_status.func(config=_cfg(ALBERTO))
    assert [o["name"] for o in out["votes"]["leading"]] == ["Alpha"] and ps.VOTE_TIE not in out["open_items"]
    assert _step_for_tool("get_plan_status", out).startswith("Checked the plan: 2 of 2 in")


def test_status_is_private_to_the_plan_and_never_says_who_voted_for_what(plan):
    out = get_plan_status.func(config=_cfg(BESTE))
    text = json.dumps(out)
    assert "@" not in text                                   # no emails
    assert not any(k in text for k in ("my_vote", "voter", "preferences", "dietary"))
    assert all(set(o) == {"option_id", "name", "votes"} for o in out["votes"]["options"])

    stranger = get_plan_status.func(config=_cfg(MAYA))
    assert stranger["found"] is False and "plan_id" not in stranger
