"""S7b gate: resolving people and ranking venues write the plan tables (no LLM needed).

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues, resolve_participants
from app.db.models import Plan, PlanOption, PlanParticipant
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))
BESTE = str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))   # Dinner Duo's group chat: Alberto (admin) + one friend


def _cfg(user=ALBERTO, chat=CHAT):
    return {"configurable": {"user_id": user, "thread_id": chat}}


def _plans(chat):
    with session_scope() as s:
        return list(s.scalars(select(Plan).where(Plan.thread_id == chat)))


def _participants(plan_id):
    with session_scope() as s:
        return {(str(p.user_id), p.is_organizer) for p in s.scalars(
            select(PlanParticipant).where(PlanParticipant.plan_id == plan_id))}


VENUES = [
    {"place_id": "p-1", "name": "Alpha", "address": "1 A St", "rating": 4.6, "price_level": "PRICE_LEVEL_MODERATE"},
    {"place_id": "p-2", "name": "Beta", "address": "2 B St", "rating": 4.1, "price_level": "PRICE_LEVEL_EXPENSIVE"},
]


def test_resolving_people_creates_one_plan_with_organizer_and_members(seeded):
    r = resolve_participants.func(config=_cfg(), people_text="")
    assert r["group_name"] == "Dinner Duo" and len(r["member_ids"]) == 2

    (plan,) = _plans(CHAT)
    assert plan.status == "planning" and plan.organizer_id == plan.organizer_id and str(plan.organizer_id) == ALBERTO
    assert plan.group_id is not None and plan.party_size == 2
    assert (ALBERTO, True) in _participants(plan.id) and len(_participants(plan.id)) == 2

    resolve_participants.func(config=_cfg(), people_text="")     # again: same plan, no duplicates
    assert len(_plans(CHAT)) == 1


def test_ranking_writes_options_and_returns_their_ids(seeded):
    out = rank_venues.func(venues=VENUES, cuisines=["italian"], config=_cfg())
    assert [v["name"] for v in out["ranked_venues"]] and all(v["option_id"] for v in out["ranked_venues"])

    (plan,) = _plans(CHAT)
    with session_scope() as s:
        opts = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)))
    assert [o.rank for o in opts] == [1, 2]
    assert {o.external_id for o in opts} == {"p-1", "p-2"}
    assert {o.price_tier for o in opts} == {2, 3}
    assert opts[0].snapshot["address"] and "group_match_score" not in opts[0].snapshot

    rank_venues.func(venues=VENUES[:1], config=_cfg())            # re-rank: upsert, no duplicates
    with session_scope() as s:
        assert s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id, PlanOption.external_id == "p-1")).rank == 1
        assert s.query(PlanOption).filter_by(plan_id=plan.id).count() == 2


def test_unknown_user_never_breaks_the_tools(seeded):
    out = rank_venues.func(venues=VENUES, config={"configurable": {"user_id": "user_001", "thread_id": "x"}})
    assert out["count"] == 2 and "option_id" not in out["ranked_venues"][0]
    assert _plans("x") == []


def test_get_plan_endpoint_returns_the_plan_to_participants_only(seeded):
    from main import app
    client = TestClient(app)
    (plan,) = _plans(CHAT)
    body = client.get(f"/api/plans/{plan.id}", params={"user_id": ALBERTO}).json()
    assert body["status"] == "planning" and len(body["options"]) == 2
    assert {p["name"] for p in body["participants"]} >= {"Alberto"}
    assert client.get(f"/api/plans/{plan.id}", params={"user_id": str(sid("user", "diego"))}).status_code == 403
    assert client.get("/api/plans/00000000-0000-0000-0000-000000000000", params={"user_id": ALBERTO}).status_code == 404


def test_ranking_in_a_group_chat_without_resolving_people_defaults_to_that_group(seeded):
    chat = str(sid("group-chat", "veg_friends"))
    rank_venues.func(venues=VENUES, config=_cfg(chat=chat))
    (plan,) = _plans(chat)
    members = _participants(plan.id)
    assert plan.group_id is not None and len(members) >= 2 and (ALBERTO, True) in members
