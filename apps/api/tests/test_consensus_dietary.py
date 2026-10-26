"""Dietary needs rank places, they never filter them (no database, no LLM). A vegan eats well at most places with
vegan options; only meat-first places (steakhouse, BBQ) are ranked down, and nothing is removed: the group decides."""

from app.services.consensus import score_and_rank

VEGAN = {"cuisines": [], "dietary": ["vegan"], "avoid": [], "budget_target": None}
NONE = {**VEGAN, "dietary": []}


def place(name, type_="Restaurant", veg=None, rating=4.5):
    return {"place_id": name, "name": name, "type": type_, "rating": rating, "vegetarian": veg}


def test_a_mixed_menu_with_vegetarian_options_ranks_with_vegan_places():
    ranked = score_and_rank([place("Mixed Bistro", veg=True), place("Green Vegan Cafe", veg=True)], VEGAN)
    scores = {p["name"]: p["group_match_score"] for p in ranked}
    assert scores["Mixed Bistro"] == scores["Green Vegan Cafe"]          # a vegan-only place gets no bonus


def test_a_steakhouse_is_ranked_down_for_a_vegan_but_kept():
    ranked = score_and_rank([place("Chicago Cut", "Steak House", veg=True, rating=4.9), place("Mixed Bistro", veg=True)], VEGAN)
    assert [p["name"] for p in ranked] == ["Mixed Bistro", "Chicago Cut"]
    assert "Mostly meat: few vegetarian choices" in ranked[1]["match_reasons"]


def test_with_no_dietary_need_a_steakhouse_is_just_a_place():
    ranked = score_and_rank([place("Chicago Cut", "Steak House", rating=4.9), place("Mixed Bistro", rating=4.5)], NONE)
    assert ranked[0]["name"] == "Chicago Cut" and not any("meat" in r.lower() for r in ranked[0]["match_reasons"])


def test_bbq_by_type_or_name():
    for p in (place("Smoque", "barbecue_restaurant"), place("Smoky BBQ Joint")):
        assert "Mostly meat: few vegetarian choices" in score_and_rank([p], VEGAN)[0]["match_reasons"]
