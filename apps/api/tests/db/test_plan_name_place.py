"""A plan's name, place and kind of outing (2026-11-02), and what's learned from the kinds people go on.

- name: its title, else its group's, else who else is in it; never a place being voted on;
- place: booked, else chosen, else the one with the most votes (a tie: the higher-ranked), else none;
- outing: plans.subcategory (routing) → `does:<activity>` signals and a group's "usually".

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.agents.tools import rank_venues
from app.db.models import Plan, PlanParticipant
from app.db.session import session_scope
from app.memory import signals
from app.persistence import votes
from app.persistence.plans import my_plans, record_participants
from scripts.seed import sid

ALBERTO, BESTE, ANU = (str(sid("user", h)) for h in ("alberto", "beste", "anu"))
VENUES = [{"place_id": f"np-{n}", "name": n, "address": "1 A St", "rating": r} for n, r in (("Alpha", 4.9), ("Beta", 4.5), ("Gamma", 4.1))]


def plan_with_options(chat):
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE, ANU])
    ranked = rank_venues.func(venues=VENUES, config={"configurable": {"user_id": ALBERTO, "thread_id": chat}})["ranked_venues"]
    with session_scope() as s:
        pid = str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))
    return pid, {v["name"]: v["option_id"] for v in ranked}


def mine(user, pid):
    return next(p for p in my_plans(user, limit=200) if p["id"] == pid)


def test_the_place_follows_the_votes_and_the_name_is_never_a_place(seeded):
    pid, opt = plan_with_options("name-place-1")
    p = mine(BESTE, pid)
    assert (p["venue_name"], p["place_status"], p["options_count"]) == (None, "none", 3)   # no votes: no place yet
    assert p["name"] == "Plan with Alberto & Anu"                                           # who else, never "Alpha"
    votes.cast_vote(pid, BESTE, opt["Beta"])
    assert (mine(BESTE, pid)["venue_name"], mine(BESTE, pid)["top_votes"]) == ("Beta", 1)    # not the first-ranked
    votes.cast_vote(pid, ANU, opt["Gamma"])
    assert mine(BESTE, pid)["venue_name"] == "Beta"                                          # a tie: the higher-ranked
    votes.cast_vote(pid, ALBERTO, opt["Gamma"])
    assert (mine(BESTE, pid)["venue_name"], mine(BESTE, pid)["top_votes"]) == ("Gamma", 2)  # moves with the votes
    assert mine(ALBERTO, pid)["name"] == "Plan with Beste & Anu"                              # as each reader sees it
    with session_scope() as s:
        s.get(Plan, uuid.UUID(pid)).title = "Minhae's birthday"
    assert mine(BESTE, pid)["name"] == "Minhae's birthday"


def test_the_kinds_of_outing_people_go_on_become_signals(seeded):
    pid, _ = plan_with_options("name-place-2")
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        plan.subcategory, plan.status, plan.start_at = "activity_venue", "completed", datetime.now(timezone.utc) - timedelta(days=10)
        for part in s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id)):
            part.response_status = "declined" if str(part.user_id) == ANU else "accepted"
    signals.refresh(uuid.UUID(BESTE))
    signals.refresh(uuid.UUID(ANU))
    with session_scope() as s:
        got = lambda u: {r[0] for r in s.execute(text("SELECT signal FROM user_signals WHERE user_id = :u"), {"u": u})}
        assert "does:activity_venue" in got(BESTE)
        assert "does:activity_venue" not in got(ANU)                       # she said she couldn't come
