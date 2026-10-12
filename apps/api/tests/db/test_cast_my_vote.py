"""S21c gate: the agent votes only as the person who sent the message (no LLM needed).

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from sqlalchemy import select

from app.agents.runner import _step_for_tool
from app.agents.tools import cast_my_vote, rank_venues, resolve_participants
from app.db.models import Message, Plan, PlanParticipant, PlanVote
from app.db.session import session_scope
from app.persistence import rsvp as rsvp_store
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))     # organizer
BESTE = str(sid("user", "beste"))
MAYA = str(sid("user", "maya"))           # not in this plan
CHAT = str(sid("group-chat", "dinner_duo"))
VENUES = [{"place_id": "m-a", "name": "Alpha", "address": "1 A St", "rating": 4.6},
          {"place_id": "m-b", "name": "Beta", "address": "2 B St", "rating": 4.2}]


def _cfg(user, chat=CHAT):
    return {"configurable": {"user_id": user, "thread_id": chat}}


@pytest.fixture(scope="module")
def plan(seeded):
    resolve_participants.func(config=_cfg(ALBERTO), people_text="")
    opts = {v["name"]: v["option_id"] for v in rank_venues.func(venues=VENUES, config=_cfg(ALBERTO))["ranked_venues"]}
    with session_scope() as s:
        return {"id": str(s.scalar(select(Plan.id).where(Plan.thread_id == CHAT))), **opts}


def _votes(plan_id):
    with session_scope() as s:
        rows = s.execute(select(PlanParticipant.user_id, PlanVote.option_id)
                         .join(PlanParticipant, PlanParticipant.id == PlanVote.participant_id)
                         .where(PlanVote.plan_id == uuid.UUID(plan_id))).all()
        return {str(u): str(o) for u, o in rows}


def _vote_cards(plan_id):
    with session_scope() as s:
        return list(s.scalars(select(Message.text).where(Message.plan_id == uuid.UUID(plan_id), Message.card_type == "vote")))


def test_the_vote_is_the_speakers_and_the_group_sees_a_card(plan):
    out = cast_my_vote.func(option_id=plan["Beta"], config=_cfg(BESTE))
    assert out["voted"] and out["voted_for"] == "Beta" and out["my_vote"] == plan["Beta"]
    assert _votes(plan["id"]) == {BESTE: plan["Beta"]}          # nobody else's vote was touched
    assert any("voted for Beta" in t for t in _vote_cards(plan["id"]))
    assert _step_for_tool("cast_my_vote", out) == "Recorded the vote for Beta"


def test_voting_again_moves_the_vote_and_the_model_cannot_name_a_voter(plan):
    cast_my_vote.func(option_id=plan["Alpha"], config=_cfg(BESTE))
    assert _votes(plan["id"]) == {BESTE: plan["Alpha"]}
    assert set(cast_my_vote.args) == {"option_id"}              # no user / voter argument exists


def test_refusals_are_clean_and_change_nothing(plan):
    before = _votes(plan["id"])
    assert cast_my_vote.func(option_id=plan["Alpha"], config=_cfg(MAYA))["reason"] == "forbidden"
    assert cast_my_vote.func(option_id=str(uuid.uuid4()), config=_cfg(ALBERTO))["reason"] == "invalid"
    assert cast_my_vote.func(option_id="not-an-id", config=_cfg(ALBERTO))["reason"] == "invalid"
    assert _votes(plan["id"]) == before

    rsvp_store.set_rsvp(plan["id"], BESTE, "declined")              # declining drops the vote (rsvp.py) ...
    assert cast_my_vote.func(option_id=plan["Beta"], config=_cfg(BESTE))["reason"] == "forbidden"
    assert BESTE not in _votes(plan["id"])                           # ... and a declined person can't vote
    rsvp_store.set_rsvp(plan["id"], BESTE, "accepted")


def test_no_plan_in_the_chat_means_nothing_to_vote_on(seeded):
    out = cast_my_vote.func(option_id=str(uuid.uuid4()), config=_cfg(ALBERTO, chat=str(sid("assistant", "alberto"))))
    assert out["voted"] is False and "no plan" in out["message"]
