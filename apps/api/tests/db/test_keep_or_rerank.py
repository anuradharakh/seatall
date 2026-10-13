"""S21j gate: when someone joins, the organizer chooses to keep their picks or re-rank for everyone, and a place
someone recommends stays on top (no LLM).

Beste likes Japanese, Mexican, Pizza; Anu likes Indian, Thai, Italian (seed). Ranked for Beste alone the sushi
place wins; ranked for both, the better-rated curry house moves up, unless Beste recommended the sushi place.
Run with local Postgres up:  make test-db
"""

from sqlalchemy import select

from app.agents import plan_context
from app.agents.plan_summary import handoff_summary
from app.agents.runner import _step_for_tool
from app.agents.tools import rank_venues, recommend_place, resolve_participants
from app.db.models import Plan, PlanOption
from app.db.session import session_scope
from scripts.seed import sid

BESTE, ANU, MAYA = (str(sid("user", h)) for h in ("beste", "anu", "maya"))
SUSHI = {"place_id": "kr-sushi", "name": "Sushi Bar", "type": "japanese_restaurant", "address": "1 A St", "rating": 4.3,
         "price_level": "PRICE_LEVEL_MODERATE"}
CURRY = {"place_id": "kr-curry", "name": "Curry House", "type": "indian_restaurant", "address": "2 B St", "rating": 4.9,
         "price_level": "PRICE_LEVEL_MODERATE"}


def _cfg(chat, user=BESTE):
    return {"configurable": {"user_id": user, "thread_id": chat}}


def _start(chat):
    """Beste's private plan with the two places ranked for her alone."""
    rank_venues.func(venues=[SUSHI, CURRY], cuisines=["japanese", "mexican", "pizza"], budget_tier=2, config=_cfg(chat))
    return _order(chat)


def _order(chat):
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        return [o.name for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank))]


def _invite(chat, **kw):
    return resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(chat), **kw)


def test_the_invite_question_also_asks_about_the_places_found_so_far(seeded):
    assert _start("kr-1") == ["Sushi Bar", "Curry House"]
    asked = _invite("kr-1")
    assert asked["status"] == "needs_confirmation"
    assert "keep your picks so far (Sushi Bar, Curry House) to share with Anu" in asked["question"]
    assert "suit you all" in asked["question"] and "options_after_invite" in asked["note"]


def test_keep_is_the_default_and_leaves_the_picks_as_they_were(seeded):
    _start("kr-2")
    done = _invite("kr-2", confirm_invite=True)                                  # "yes" (said nothing about the places)
    assert done["invited"] == ["Anu"] and "options_reranked_for_everyone" not in done
    assert _order("kr-2") == ["Sushi Bar", "Curry House"]


def test_refresh_re_ranks_the_saved_places_for_everyone(seeded):
    _start("kr-3")
    done = _invite("kr-3", confirm_invite=True, options_after_invite="refresh")  # "yes, find places for both of us"
    assert done["options_reranked_for_everyone"] == ["Curry House", "Sushi Bar"] == _order("kr-3")
    assert _step_for_tool("resolve_participants", done) == "Invited Anu and re-ranked the places for everyone"


def test_a_recommended_place_stays_on_top_and_everyone_is_told(seeded):
    _start("kr-4")
    plan_block = plan_context.build("kr-4", None, BESTE)
    sushi_id = next(line.split("option_id ")[1].split(" ")[0] for line in plan_block.splitlines() if "Sushi Bar" in line)
    curry_id = next(line.split("option_id ")[1].split(" ")[0] for line in plan_block.splitlines() if "Curry House" in line)

    out = recommend_place.func(option_id=sushi_id, config=_cfg("kr-4"))       # "I want to recommend Sushi Bar to Anu"
    assert out["done"] and out["recommended_by"] == ["Beste"] and _order("kr-4") == ["Sushi Bar", "Curry House"]
    assert _step_for_tool("recommend_place", out) == "Marked Sushi Bar as a recommendation"

    _invite("kr-4", confirm_invite=True, options_after_invite="refresh")       # re-ranked for both: Curry scores higher ...
    assert _order("kr-4") == ["Sushi Bar", "Curry House"]                      # ... but the recommendation stays first
    assert curry_id                                                            # (the other option is still there)
    assert "Sushi Bar — option_id" in plan_context.build("kr-4", None, BESTE) and \
        "— recommended by Beste" in plan_context.build("kr-4", None, BESTE)
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == "kr-4")))
    assert "• Beste recommends: Sushi Bar" in handoff_summary(plan_id)

    assert recommend_place.func(option_id=sushi_id, config=_cfg("kr-4", user=MAYA))["done"] is False   # not in the plan
