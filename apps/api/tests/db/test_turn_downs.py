"""A5: why someone turned a place down is kept in their own words (no fixed list), the same meaning shares one phrase,
and it becomes a rejects:<reason> signal for the speaker only (a fake embedding; no Vertex, no LLM).

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from sqlalchemy import delete, select

from app.agents.tools import note_why_not
from app.db.models import ActivityEvent, PlanOption, UserSignal
from app.db.session import session_scope
from app.memory import turn_downs
from app.persistence import plans as plan_store
from scripts.seed import sid

ALBERTO, BESTE, TOM = (str(sid("user", h)) for h in ("alberto", "beste", "tom"))
CHAT = "chat-turn-downs"

# same meaning -> the same direction; different meanings -> far apart
MEANS = {"too pricey": (1, 0, 0), "too expensive": (0.98, 0.2, 0), "no parking": (0, 1, 0), "too loud": (0, 0, 1),
         "the wait is too long": (0.3, 0.3, 0.9)}


def fake_vector(phrase):
    return MEANS.get(phrase)


@pytest.fixture
def plan(seeded, monkeypatch):
    monkeypatch.setattr(turn_downs, "_vector", fake_vector)
    with session_scope() as s:
        s.execute(delete(ActivityEvent).where(ActivityEvent.type == turn_downs.TYPE))
    from app.memory import signals
    for u in (ALBERTO, BESTE):
        signals.refresh(uuid.UUID(u))                                   # no reasons left from an earlier test
    plan_store.record_participants(CHAT, ALBERTO, None, [ALBERTO, BESTE])
    pid = plan_store.current_plan_id(CHAT)
    with session_scope() as s:
        plan = s.get(plan_store.Plan, uuid.UUID(pid))
        plan_store.save_options(s, plan, [{"place_id": f"p-{n}", "name": n, "types": ["restaurant"], "group_match_score": 80,
                                           "match_reasons": []} for n in ("Avec", "Beatrix")])
        options = {o.name: str(o.id) for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id))}
    return {"id": pid, "options": options}


def _cfg(user):
    return {"configurable": {"user_id": user, "thread_id": CHAT}}


def _signals(user):
    with session_scope() as s:
        return {r.signal: float(r.weight) for r in s.scalars(select(UserSignal).where(UserSignal.user_id == uuid.UUID(user)))}


def test_a_reason_is_kept_in_their_words_and_becomes_their_signal(plan):
    out = note_why_not.func(option_id=plan["options"]["Avec"], reason="  Too far, honestly. ", about_speaker=True, config=_cfg(BESTE))
    assert out == {"done": True, "option": "Avec", "reason": "too far, honestly"}
    assert "rejects:too far, honestly" in _signals(BESTE)
    assert not any(k.startswith("rejects:") for k in _signals(ALBERTO))           # the speaker's own, nobody else's


def test_anything_they_say_is_kept_and_the_same_meaning_shares_one_phrase(plan):
    note_why_not.func(option_id=plan["options"]["Avec"], reason="too pricey", about_speaker=True, config=_cfg(BESTE))
    same = note_why_not.func(option_id=plan["options"]["Beatrix"], reason="too expensive", about_speaker=True, config=_cfg(ALBERTO))
    new = note_why_not.func(option_id=plan["options"]["Beatrix"], reason="the wait is too long", about_speaker=True, config=_cfg(ALBERTO))
    odd = note_why_not.func(option_id=plan["options"]["Avec"], reason="my ex works there", about_speaker=True, config=_cfg(ALBERTO))
    assert same["reason"] == "too pricey"                                          # means the same: joins it
    assert new["reason"] == "the wait is too long" and odd["reason"] == "my ex works there"   # not on any list: kept
    assert {"rejects:too pricey", "rejects:the wait is too long", "rejects:my ex works there"} <= set(_signals(ALBERTO))


def test_without_embeddings_the_phrase_is_kept_as_said():
    assert turn_downs.same_as("too expensive", ["too pricey"], vector=lambda p: None) == "too expensive"
    assert turn_downs.tidy('"No PARKING!!"') == "no parking"


def test_only_this_plans_options_and_people_in_it(plan):
    assert note_why_not.func(option_id=str(uuid.uuid4()), reason="too far", about_speaker=True, config=_cfg(BESTE))["done"] is False
    assert note_why_not.func(option_id=plan["options"]["Avec"], reason="too far", about_speaker=True, config=_cfg(TOM))["done"] is False
    assert note_why_not.func(option_id=plan["options"]["Avec"], reason="  ", about_speaker=True, config=_cfg(BESTE))["done"] is False
    with session_scope() as s:
        saved = list(s.scalars(select(ActivityEvent.payload).where(ActivityEvent.type == turn_downs.TYPE)))
    assert saved == [] or all(set(p) == {"option_id", "reason"} for p in saved)    # never their words beyond the reason


def test_a_reason_about_someone_else_is_never_saved(plan):
    out = note_why_not.func(option_id=plan["options"]["Avec"], reason="too far", about_speaker=False, config=_cfg(BESTE))
    assert out["done"] is False and out["saved"] is False
    assert not any(k.startswith("rejects:") for k in _signals(BESTE))
