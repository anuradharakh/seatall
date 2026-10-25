"""4b: dietary needs come up only once we know the outing involves food, and searches always rank by everyone's
needs in code (so hiding them in a reply can never drop someone's vegan need). Minhae is vegan in the seed. No LLM.

Run with local Postgres up:  make test-db
"""

from app.agents import tools
from scripts.seed import sid

BESTE = str(sid("user", "beste"))


def cfg(chat, routing=None, said="Lincoln Park Zoo on Saturday with Minhae?"):
    return {"configurable": {"user_id": BESTE, "thread_id": chat, "chat_id": chat, "user_timezone": "America/Chicago",
                             "run": {"user_message": said, **({"routing": routing} if routing else {})}}}


def test_not_known_to_be_food_shows_no_dietary_needs(seeded):
    # zoo / birthday-at-home traces: the reply talked about gluten-free and vegan for a plan with no meal
    out = tools.resolve_participants.func(person_names=["Minhae"], config=cfg("food-1"))
    assert "dietary_must_accommodate" not in out
    assert out["data_gaps"]["ask_dietary_once"] == []                     # and nobody is asked about them


def test_a_meal_shows_them_whether_the_model_or_the_outing_sheet_says_so(seeded):
    said = tools.resolve_participants.func(person_names=["Minhae"], food_outing=True, config=cfg("food-2"))
    assert "vegan" in said["dietary_must_accommodate"]
    sheet = tools.resolve_participants.func(person_names=["Minhae"], config=cfg("food-3", routing={"food": "yes"}))
    assert "vegan" in sheet["dietary_must_accommodate"]
    maybe = tools.resolve_participants.func(person_names=["Minhae"], config=cfg("food-4", routing={"food": "maybe"}))
    assert "dietary_must_accommodate" not in maybe                         # a bar: maybe food, not brought up


def test_ranking_uses_everyones_needs_even_when_the_model_passes_none(seeded):
    chat = "food-5"
    tools.resolve_participants.func(person_names=["Minhae"], config=cfg(chat))             # needs hidden here
    venues = [{"place_id": "cut", "name": "Chicago Cut", "type": "Steak House", "rating": 4.9, "vegetarian": True},
              {"place_id": "bistro", "name": "Mixed Bistro", "type": "Restaurant", "rating": 4.5, "vegetarian": True}]
    ranked = tools.rank_venues.func(venues=venues, config=cfg(chat, said="find us dinner"))["ranked_venues"]
    assert [v["name"] for v in ranked] == ["Mixed Bistro", "Chicago Cut"]               # Minhae's vegan need, in code


def test_a_plan_at_home_has_no_budget(seeded):
    # potluck traces: "Also, budgets range from $ to $$$": at someone's home everyone brings what they agreed on
    from app.agents import plan_context
    out = tools.resolve_participants.func(person_names=["Minhae", "Anu"], at_home=True, config=cfg("home-1"))
    assert "budget" not in out and not [c for c in out["conflicts"] if c["type"] == "budget"]
    by_routing = tools.resolve_participants.func(person_names=["Minhae"], config=cfg("home-2", routing={"restaurants": "none"}))
    assert "budget" not in by_routing
    out_there = tools.resolve_participants.func(person_names=["Minhae"], config=cfg("home-3"))
    assert "budget" in out_there                                            # a plan out still has one
    from sqlalchemy import select
    from app.db.models import Plan
    from app.db.session import session_scope
    with session_scope() as s:
        pid = str(s.scalar(select(Plan).where(Plan.thread_id == "home-1")).id)
    assert "- Budget:" not in plan_context.build("home-1", pid, BESTE, None, at_home=True)
    assert "- Budget:" in plan_context.build("home-1", pid, BESTE, None)


def test_no_area_is_made_up_from_the_organizers_home(seeded):
    # decided 2026-10-24: with no area chosen and no usual one for the group, ask; never search near the organizer's
    # own home (or "the Loop") without saying so
    out = tools.resolve_participants.func(person_names=["Minhae"], food_outing=True, config=cfg("area-1"))
    assert out["location"]["area"] is None and "ask once which area works for everyone" in out["location"]["note"]
