"""S22a gate: a price request said in chat is saved on the plan and survives a change of who is coming (no LLM).

Replays the bug: drinks -> "cheaper" -> "add Anu" re-ranked at the default $$ and dropped "cheaper".
Run with local Postgres up:  make test-db
"""

import uuid

from sqlalchemy import select

from app.agents import plan_context
from app.agents.runner import _step_for_tool
from app.agents.tools import rank_venues, resolve_participants, set_plan_budget
from app.db.models import Plan, PlanParticipant
from app.db.session import session_scope
from scripts.seed import sid

SAM = str(sid("user", "sam"))           # brand-new user: no budget in the profile
ANU = str(sid("user", "anu"))           # declined to share a budget
ALBERTO = str(sid("user", "alberto"))
MAYA = str(sid("user", "maya"))
VENUES = [{"place_id": "b-a", "name": "Alpha Bar", "address": "1 A St", "rating": 4.6, "price_level": "PRICE_LEVEL_INEXPENSIVE"},
          {"place_id": "b-b", "name": "Beta Lounge", "address": "2 B St", "rating": 4.8, "price_level": "PRICE_LEVEL_EXPENSIVE"}]


def _said(cfg, message):
    """The same config with the person's own message in this run (naming someone is what adds them)."""
    return {"configurable": {**cfg["configurable"], "run": {"user_message": message}}}


def _cfg(user, chat):
    return {"configurable": {"user_id": user, "thread_id": chat}}


def _plan(chat):
    with session_scope() as s:
        return s.scalar(select(Plan).where(Plan.thread_id == chat))


def test_cheaper_then_adding_a_friend_keeps_the_budget(seeded):
    chat = "chat_budget_1"                                         # a private chat id, as the web app makes them
    rank_venues.func(venues=VENUES, config=_cfg(SAM, chat))       # "drinks tonight": the plan exists now
    out = set_plan_budget.func(tier=1, config=_cfg(SAM, chat))    # "cheaper option"
    assert out["done"] and out["budget_tier"] == 1
    assert _step_for_tool("set_plan_budget", out) == "Set the budget to $"

    added = resolve_participants.func(people_text="add Anu", person_names=["Anu"],
                                      config=_said(_cfg(SAM, chat), "let's add Anu"))
    assert added["status"] == "resolved" and ANU in added["member_ids"]
    assert added["budget"]["tier"] == 1 and added["budget"]["source"] == "plan"        # not the default $$
    assert _plan(chat).budget_tier == 1

    block = plan_context.build(chat, None, SAM)
    assert "- Budget: $ (cheap) (set for this plan" in block


def test_the_plan_budget_wins_over_profiles_and_can_be_raised_again(seeded):
    chat = "chat_budget_2"
    resolve_participants.func(people_text="Beste", person_names=["Beste"], config=_cfg(SAM, chat))
    assert set_plan_budget.func(tier=3, config=_cfg(SAM, chat))["done"]               # "let's splurge"
    again = resolve_participants.func(people_text="Beste and Anu", person_names=["Beste", "Anu"],
                                      config=_said(_cfg(SAM, chat), "Beste and Anu"))
    assert ANU in again["member_ids"]
    assert again["budget"] == {**again["budget"], "tier": 3, "source": "plan"}
    assert set_plan_budget.func(tier=3, config=_cfg(SAM, chat))["changed"] == []         # same value: nothing to say


def test_a_price_request_before_any_plan_starts_one_instead_of_being_lost(seeded):
    chat = "chat_budget_3"
    assert _plan(chat) is None
    assert set_plan_budget.func(tier=2, config=_cfg(SAM, chat))["done"]
    plan = _plan(chat)
    assert plan.budget_tier == 2 and str(plan.organizer_id) == SAM


def test_bad_values_and_outsiders_are_refused(seeded):
    chat = "chat_budget_4"
    rank_venues.func(venues=VENUES, config=_cfg(SAM, chat))
    assert set_plan_budget.func(tier=7, config=_cfg(SAM, chat))["done"] is False
    with session_scope() as s:                                     # Maya joins the chat's plan by id, then declines
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        s.add(PlanParticipant(plan_id=plan.id, user_id=uuid.UUID(MAYA), response_status="declined"))
    refused = set_plan_budget.func(tier=1, config={"configurable": {
        "user_id": MAYA, "thread_id": chat, "run": {"plan_id": str(_plan(chat).id)}}})
    assert refused["done"] is False and "in the plan" in refused["message"]
    assert _plan(chat).budget_tier is None


def test_cheaper_and_pricier_are_stepped_by_the_server(seeded):
    """Batch 4c: the model did the arithmetic from one of two sources; now the server steps from the plan's budget,
    else the group's, and stops at $ and $$$$."""
    chat = "budget-steps"
    rank_venues.func(venues=VENUES, config=_cfg(ALBERTO, chat))
    first = set_plan_budget.func(change="cheaper", config=_cfg(ALBERTO, chat))
    assert first["done"] is True and _plan(chat).budget_tier == first["budget_tier"] >= 1
    while _plan(chat).budget_tier > 1:
        set_plan_budget.func(change="cheaper", config=_cfg(ALBERTO, chat))
    floor = set_plan_budget.func(change="cheaper", config=_cfg(ALBERTO, chat))
    assert floor["done"] is False and floor["budget_tier"] == 1                         # already as low as it goes
    assert set_plan_budget.func(change="pricier", config=_cfg(ALBERTO, chat))["budget_tier"] == 2
    assert set_plan_budget.func(config=_cfg(ALBERTO, chat))["done"] is False             # nothing given


def test_a_price_for_this_outing_said_as_a_preference_becomes_the_plans_budget(seeded):
    from app.agents.tools import remember_preference
    from app.db.models import UserPreferences
    chat = "budget-pref"
    rank_venues.func(venues=VENUES, config=_cfg(ALBERTO, chat))
    out = remember_preference.func(kind="one_off", field="budget_tier", values=["$"], quote="cheap tonight",
                                   config=_cfg(ALBERTO, chat))
    assert out["saved_as"] == "the plan's budget" and _plan(chat).budget_tier == 1
    with session_scope() as s:                                                           # never Alberto's profile
        prefs = s.scalar(select(UserPreferences).where(UserPreferences.user_id == uuid.UUID(ALBERTO)))
        assert prefs is None or prefs.budget_tier != 1 or prefs.field_meta.get("budget_tier", {}).get("source") != "chat"
