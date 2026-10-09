"""S9d gate: learned signals come from what people do, decay with age, and are only ever shared as counts.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues
from app.db.models import Plan, PlanOption, PlanParticipant, PlanVote, UserSignal, VenueFeedback
from app.db.session import session_scope
from app.memory import signals
from app.persistence.plans import record_participants
from app.persistence.votes import cast_vote
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
THREAD = "signals-chat"
VENUES = [{"place_id": "s-it", "name": "Trattoria", "address": "1 A St", "type": "italian_restaurant", "price_level": "PRICE_LEVEL_MODERATE", "rating": 4.5},
          {"place_id": "s-th", "name": "Thai House", "address": "2 B St", "type": "thai_restaurant", "price_level": "PRICE_LEVEL_EXPENSIVE", "rating": 4.2}]


@pytest.fixture(scope="module")
def plan(seeded):
    record_participants(THREAD, ALBERTO, None, [ALBERTO, BESTE])
    ids = {v["name"]: v["option_id"] for v in rank_venues.func(
        venues=VENUES, config={"configurable": {"user_id": ALBERTO, "thread_id": THREAD}})["ranked_venues"]}
    with session_scope() as s:
        return {"id": str(s.scalar(select(Plan.id).where(Plan.thread_id == THREAD))), "italian": ids["Trattoria"], "thai": ids["Thai House"]}


def sigs(user):
    with session_scope() as s:
        return {r.signal: (float(r.weight), r.evidence_count) for r in s.scalars(select(UserSignal).where(UserSignal.user_id == uuid.UUID(user)))}


def test_a_vote_becomes_a_small_signal(plan):
    cast_vote(plan["id"], ALBERTO, plan["italian"])
    signals.refresh(uuid.UUID(ALBERTO))
    got = sigs(ALBERTO)
    assert got["likes:italian_restaurant"][1] == 1 and 0.2 < got["likes:italian_restaurant"][0] < 0.26      # 1 / (1 + 3)
    assert got["price_tier:2"][1] == 1 and "likes:thai_restaurant" not in got


def test_going_and_feedback_count_for_more(plan):
    with session_scope() as s:
        p = s.get(Plan, uuid.UUID(plan["id"]))
        p.selected_option_id, p.start_at = uuid.UUID(plan["italian"]), datetime.now(timezone.utc)
        for part in s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == p.id)):
            part.response_status = "accepted"
            part.attended = part.user_id == uuid.UUID(ALBERTO)
        s.add(VenueFeedback(plan_id=p.id, user_id=uuid.UUID(BESTE), rating=-1, comment="too loud"))
    signals.refresh()
    alberto, beste = sigs(ALBERTO), sigs(BESTE)
    assert alberto["likes:italian_restaurant"] == (pytest.approx(4 / 7, abs=0.01), 2)      # vote (1) + attended (3): 4 / (4 + 3)
    assert beste["dislikes:italian_restaurant"] == (pytest.approx(0.5, abs=0.01), 1)       # 👎: 3 / (3 + 3)
    assert "price_tier:2" in alberto and "price_tier:2" not in beste                       # a 👎 doesn't make a price preference
    assert "likes:italian_restaurant" not in beste                                         # went along, then 👎: the 👎 wins


def test_old_evidence_counts_for_less_and_running_twice_changes_nothing(plan):
    now = datetime.now(timezone.utc)
    before = sigs(ALBERTO)
    signals.refresh(uuid.UUID(ALBERTO))
    assert sigs(ALBERTO) == before                                                         # idempotent
    signals.refresh(uuid.UUID(ALBERTO), now=now + timedelta(days=signals.HALF_LIFE_DAYS))   # six months later
    assert sigs(ALBERTO)["likes:italian_restaurant"][0] == pytest.approx(2 / 5, abs=0.01)   # 4 points halve to 2: 2 / (2 + 3)
    signals.refresh(uuid.UUID(ALBERTO))


def test_signals_without_evidence_disappear(plan):
    with session_scope() as s:
        s.query(PlanVote).filter(PlanVote.plan_id == uuid.UUID(plan["id"])).delete()
        p = s.get(Plan, uuid.UUID(plan["id"]))
        p.selected_option_id = None
    signals.refresh(uuid.UUID(ALBERTO))
    assert sigs(ALBERTO) == {}


def test_the_group_only_hears_counts_and_people_see_their_own(plan):
    cast_vote(plan["id"], ALBERTO, plan["italian"])
    cast_vote(plan["id"], BESTE, plan["italian"])
    signals.refresh()
    with session_scope() as s:
        lean = signals.lean(s, [uuid.UUID(ALBERTO), uuid.UUID(BESTE)], min_weight=0.2)
    assert lean[0] == {"signal": "likes:italian_restaurant", "people": 2, "of": 2}
    assert ALBERTO not in str(lean) and BESTE not in str(lean)

    from main import app
    mine = TestClient(app).get("/api/me/signals", params={"user_id": ALBERTO}).json()["signals"]
    assert mine[0]["signal"] in ("likes:italian_restaurant", "price_tier:2") and mine[0]["evidence_count"] == 1
