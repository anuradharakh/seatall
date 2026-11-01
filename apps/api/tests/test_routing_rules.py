"""S24b: the outing registry and the routing facts are pure (no database, no Jev)."""

import pytest

from app.agents import prompt, routing
from app.agents.routing import RouteDecision
from app.registry import outings


def d(label, p=0.9, runner=None, others=None, where=None, wp=0.9, occ=None, op=0.9):
    """A decision as classify() builds it from Jev's three answers (category added up, likeliest activities)."""
    probs = {label: p, **(others or {})}
    cat, cat_p, maybe = routing._categorise(probs)
    return RouteDecision(label, p, runner, None, "jev-test", 120, cat, cat_p, maybe,
                         where, wp if where else None, occ, op if occ else None)


def f(decision, previous=None, asked=False, changes=0, where=None, occasion=None, people=None):
    return routing.facts(decision, previous, asked, changes, where, occasion, people)


# ── The registry: the team's slim sheet ─────────────────────────────────────────────────────────────────────────

def test_the_registry_is_the_slim_sheet_marked_as_estimates():
    reg = outings.load()
    assert len(reg) == 32 and outings.categories() == ["Food & Drinks", "Things to Do", "Out & About", "At Home", "Trips"]
    assert "estimate" in outings.source()
    assert {o.where for o in reg.values()} == {"Out", "Home", "Either"}
    hows = {h.strip() for o in reg.values() for h in o.how_to_book.split(" or ")}
    assert hows == set(routing.BOOKING)                         # every way of booking has a line for the agent
    meal = reg["restaurant_meal"]
    assert (meal.category, meal.section, meal.how_to_book) == ("Food & Drinks", "food_drinks", "table")
    assert meal.hint().startswith("typical (team estimate):") and "1–3 days" in meal.hint()


def test_occasions_come_in_rule_groups():
    occ = outings.occasions()
    assert len(occ) == 16 and {"none", "other_occasion", "bachelor_bachelorette", "coming_of_age"} <= set(occ)
    assert occ["date_night"].rule_group == "couple" and occ["birthday"].rule_name == "Celebrate someone"
    assert outings.occasion("none") is None and outings.occasion("birthday").name == "Birthday"


@pytest.mark.parametrize("section", sorted(outings.SECTIONS))
def test_every_section_has_a_strategy_file(section):
    assert (prompt.PROMPTS / "strategy" / f"{section}.md").is_file()
    assert {o.section for o in outings.load().values()} | {"celebrations"} == set(outings.SECTIONS)


# ── WHAT ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_confident_label_is_clear_and_an_unsure_one_with_no_type_yet_is_unclear():
    clear = f(d("restaurant_meal", 0.88))
    assert clear.status == "clear" and clear.current.name == "Restaurant Meal" and routing.sections(clear) == ["food_drinks"]
    unsure = f(d("restaurant_meal", 0.4))
    assert unsure.status == "unclear" and unsure.current is None and routing.sections(unsure) == []
    assert f(d("unclear", 0.9)).status == "unclear"
    # live case: "haha sounds good see you there" came back not_planning at only 0.57 -- still no question
    chatter = f(d("not_planning", 0.57))
    assert chatter.status == "not_planning" and routing.plan_line(chatter) == ""


def test_a_plan_keeps_its_activity_through_chatter_and_vague_messages():
    kept = f(d("not_planning", 0.95), "restaurant_meal")
    assert kept.status == "kept" and kept.current.name == "Restaurant Meal"
    assert f(d("activity_venue", 0.3), "restaurant_meal").status == "kept"
    refined = f(d("fine_dining_tasting_menu", 0.9), "restaurant_meal")
    assert refined.status == "clear" and refined.current.name == "Fine Dining / Tasting Menu"    # same category: no confirm
    vague = f(d("any_food_and_drinks", 0.9), "bar")
    assert vague.status == "clear" and vague.current.name == "Bar"          # "not said" keeps the activity it had


def test_a_change_of_category_is_flagged_once_then_as_flip_flopping():
    changed = f(d("activity_venue", 0.9), "restaurant_meal")
    assert changed.status == "changed" and changed.previous.name == "Restaurant Meal"
    assert f(d("karaoke", 0.8), "activity_venue", changes=1).status == "flip_flop"


def test_mixed_and_unknown():
    assert f(d("mixed", 0.7)).status == "mixed"
    unknown = f(RouteDecision("unknown", None), "bar")
    assert unknown.status == "unknown" and routing.plan_line(unknown) == ""


def test_an_activity_is_named_only_when_jev_is_sure_of_it_within_its_category():
    unsure = f(d("bar", 0.6, others={"club_dancing": 0.3}))
    assert unsure.current.name == "Food & Drinks, activity not said"
    assert "maybe Bar or Club / Dancing" in routing.plan_line(unsure)
    assert f(d("bar", 0.93)).current.name == "Bar"


def test_mixed_means_different_places_not_several_things_at_one_place():
    mixed = routing.criteria()["mixed"]
    assert "different places" in mixed and "board games and wine at my place" in mixed and "drag brunch" in mixed


def test_an_unsure_mixed_does_not_dilute_the_real_category():
    probs = {"mixed": 0.49, "games_board_card_video": 0.47, "any_at_home": 0.03}
    cat, cat_p, maybe = routing._categorise(probs)
    got = f(RouteDecision("mixed", 0.49, "games_board_card_video", 0.47, "jev", 90, cat, cat_p, maybe))
    assert got.status == "clear" and got.current.category == "At Home"
    # live, after the clearer descriptions: Games 0.79 of At Home's 0.82, mixed 0.15 -- the activity is still named
    probs = {"games_board_card_video": 0.79, "any_at_home": 0.03, "mixed": 0.15, "bar": 0.03}
    cat, cat_p, maybe = routing._categorise(probs)
    got = f(RouteDecision("games_board_card_video", 0.79, "mixed", 0.15, "jev", 90, cat, cat_p, maybe))
    assert got.current.name == "Games (Board / Card / Video)"


def test_a_confident_mixed_stays_mixed():
    assert f(RouteDecision("mixed", 1.0, "restaurant_meal", 0.0, "jev", 90, None, None, ())).status == "mixed"


# ── WHERE ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_game_night_at_mine_is_games_at_home_without_guessing_board_or_video():
    got = f(d("games_board_card_video", 0.9, where="home"))
    assert got.current.name == "Games (Board / Card / Video)" and got.where == "home"
    assert routing.sections(got) == ["hangouts"]
    line = routing.plan_line(got)
    assert "at someone's home" in line and "Booked as" not in line
    assert "typical" not in line                                 # the estimates are for going out, not for home


def test_where_comes_from_jev_then_the_activity_then_the_plan():
    assert f(d("activity_venue", 0.9, where="not_said")).where == "out"          # bowling only happens out
    potluck = f(d("everyone_brings_cooks_potluck_bbq_cook_together", 0.9, where="not_said"))
    assert potluck.where == "home" and routing.sections(potluck) == ["hangouts"]
    movies = f(d("movies", 0.9, where="not_said"))
    assert movies.where == "not_said" and "Where: not said" in routing.plan_line(movies)
    assert f(d("movies", 0.9, where="not_said"), "movies", where="home").where == "home"   # the plan said so before
    assert f(d("movies", 0.9, where="out"), "movies", where="home").where == "out"         # a confident answer wins
    assert f(d("movies", 0.9, where="out", wp=0.4)).where == "not_said"


def test_a_bar_at_home_is_drinks_at_home():
    got = f(d("bar", 0.9, where="home"))
    assert got.where == "home" and routing.sections(got) == ["hangouts"]


# ── OCCASION ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_laser_tag_for_my_birthday_is_an_activity_and_an_occasion():
    got = f(d("activity_venue", 0.9, where="out", occ="birthday"))
    assert got.current.name == "Activity Venue" and got.occasion.name == "Birthday"
    assert routing.sections(got) == ["things_to_do", "celebrations"]
    assert "Occasion: Birthday (Celebrate someone)" in routing.plan_line(got)


def test_an_occasion_sticks_and_none_never_erases_it():
    assert f(d("not_planning", 0.9, occ="none"), "bar", occasion="birthday").occasion.name == "Birthday"
    assert f(d("bar", 0.9, occ="birthday", op=0.4)).occasion is None                       # not sure enough
    assert f(d("bar", 0.9, occ="anniversary"), "bar", occasion="birthday").occasion.name == "Anniversary"


def test_a_couples_occasion_needs_a_couple():
    girls = f(d("bar", 0.9, occ="date_night"), people=5)              # "date night with the girls!"
    assert girls.occasion is None and girls.occasion_dropped == "date_night"
    assert f(d("bar", 0.9, occ="date_night"), people=2).occasion.name == "Date Night"
    assert f(d("bar", 0.9, occ="date_night"), people=None).occasion.name == "Date Night"   # unknown: keep it


def test_an_occasion_without_an_activity_still_reaches_the_agent():
    got = f(d("unclear", 0.9, occ="bachelor_bachelorette"))           # "planning Maya's bachelorette"
    assert got.status == "unclear" and routing.sections(got) == ["celebrations"]
    assert "Bachelor / Bachelorette" in routing.plan_line(got)


# ── What Jev and the agent read ─────────────────────────────────────────────────────────────────────────────────

def test_jev_gets_three_questions_with_the_words_from_the_sheet():
    q = routing.questions()
    assert set(q) == {"what", "where", "occasion"}
    what = q["what"][1]
    assert len(what) == 32 + 5 + 3 and "any_at_home" in what
    assert "FIFA" in what["games_board_card_video"] and "board games" in what["games_board_card_video"]
    assert "Not this:" in what["bar"]                              # the near-twins are told apart
    assert set(q["where"][1]) == {"out", "home", "not_said"} and len(q["occasion"][1]) == 16


def test_the_line_states_facts_and_marks_estimates():
    clear = routing.plan_line(f(d("restaurant_meal", 0.88)))
    assert clear.startswith("Outing: Restaurant Meal (Food & Drinks, 0.88).") and "Booked as a table" in clear
    assert "never as a fact or a quote" in clear
    show = routing.plan_line(f(d("show_theater_comedy_drag_opera", 0.9)))
    assert "you can't search or buy tickets yet" in show
    changed = routing.plan_line(f(d("activity_venue", 0.9), "restaurant_meal"))
    assert "was Restaurant Meal" in changed and "Confirm" in changed
    assert "ask once" in routing.plan_line(f(d("unclear", 0.9)))
    assert "don't ask again" in routing.plan_line(f(d("unclear", 0.9), asked=True))


def test_the_prompt_is_unchanged_without_routing_and_gains_the_sections_with_it():
    base = prompt.build_system_prompt("America/Chicago", "America/Chicago", "# This plan\n- x")
    assert base == prompt.build_system_prompt("America/Chicago", "America/Chicago", "# This plan\n- x", None)
    # with no outing picked, every outing file is in (batch 6: routing off left them all out)
    assert all(h in base for h in ("# Food and drinks", "# Things to do", "# Occasions", "# Hangouts"))
    assert "# The outing" not in base
    live = prompt.build_system_prompt("America/Chicago", "America/Chicago", "# This plan\n- x",
                                      {"sections": ["food_drinks", "celebrations"], "line": "Outing: Bar.\n- Occasion: Birthday."})
    assert "# Food and drinks" in live and "# Occasions" in live and "# Hangouts" not in live
    assert live.index("# The outing") < live.index("# This plan") and "\n- Occasion: Birthday." in live


# ── S24b2: the restaurant flow and tools, by routing's restaurant level ─────────────────────────────────────────

FLOW = "# Places with a table, and booking"
SEARCH_STEP = "# Finding a place"


def test_the_restaurant_flow_has_its_own_files_and_is_in_todays_prompt():
    today = prompt.build_system_prompt("America/Chicago", "America/Chicago")
    assert FLOW in today and SEARCH_STEP in today and '"Why this pick? (Bar La Rue)"' in today
    search = prompt.static_prompt(restaurants="search")
    assert SEARCH_STEP in search and '"Why this pick? (Bar La Rue)"' in search and FLOW not in search
    assert "- search_places:" in search and "- book_reservation:" not in search
    none = prompt.static_prompt(restaurants="none")
    assert SEARCH_STEP not in none and FLOW not in none and "- search_places:" not in none
    for trimmed in (search, none):
        assert "Call resolve_participants before anything else" in trimmed      # the shared steps stay
        assert prompt._part("rules.md") in trimmed                              # the rules are never trimmed
    full = len(prompt.static_prompt().split())
    assert full - 600 > len(none.split()) and full - 300 > len(search.split()) > len(none.split())   # batch 6: shorter files


@pytest.mark.parametrize("decision, previous, where, level", [
    (d("restaurant_meal", 0.9), None, None, "full"),                     # food
    (d("bar_crawl", 0.9), None, None, "full"),                           # still Food & Drinks
    (d("bar", 0.9, where="home"), None, None, "none"),                   # drinks at someone's home
    (d("games_board_card_video", 0.9, where="home"), None, None, "none"),
    (d("show_theater_comedy_drag_opera", 0.9), None, None, "search"),    # can still find the comedy club
    (d("activity_venue", 0.9), None, None, "search"),                    # can still find bowling alleys
    (d("trip_day_trip_weekend_away_camping", 0.9), None, None, "search"),
    (d("not_planning", 0.9), "activity_venue", None, "search"),          # kept: still bowling
    (d("mixed", 0.9), None, None, "full"),                               # dinner then a show
    (d("unclear", 0.9, where="home"), None, None, "full"),               # what they'll do isn't said yet
    (d("not_planning", 0.9), None, None, "full"),                        # chatter, no type yet
    (d("activity_venue", 0.9), "restaurant_meal", None, "full"),         # changed: the plan is in flux
    (RouteDecision("unknown", None), "activity_venue", None, "full"),    # Jev down
])
def test_the_restaurant_level_follows_how_sure_routing_is(decision, previous, where, level):
    assert routing.restaurant_level(f(decision, previous, where=where), has_venues=False) == level


def test_a_plan_with_venue_options_or_a_booking_always_gets_everything():
    assert routing.restaurant_level(f(d("games_board_card_video", 0.9, where="home")), has_venues=True) == "full"


def test_the_unclear_line_keeps_the_usual_order():
    # A/B: "Minhae's birthday at my place" (activity unclear) made the agent ask instead of checking calendars
    line = routing.plan_line(f(d("unclear", 0.9, occ="birthday")))
    assert "Carry on as usual (who's coming, then check_availability" in line and "ask once" in line


def test_the_tools_follow_the_restaurant_level():
    from app.agents.tools import ALL_TOOLS, RESTAURANT_TOOLS, TABLE_TOOLS, tools_for
    assert tools_for(None) == ALL_TOOLS and tools_for({"restaurants": "full"}) == ALL_TOOLS
    search = [t.name for t in tools_for({"restaurants": "search"})]
    assert "search_places" in search and "rank_venues" in search and not set(TABLE_TOOLS) & set(search)
    none = [t.name for t in tools_for({"restaurants": "none"})]
    assert len(none) == len(ALL_TOOLS) - len(RESTAURANT_TOOLS) and not set(RESTAURANT_TOOLS) & set(none)
    assert {"resolve_participants", "check_availability", "cancel_booking", "cast_my_vote"} <= set(none)
    trimmed = prompt.static_prompt(restaurants="none")
    kept = [line for line in prompt._part("tools.md").splitlines() if not any(line.startswith(f"- {n}:") for n in RESTAURANT_TOOLS)]
    assert all(line in trimmed for line in kept)                       # every other tool line, word for word


def test_only_the_category_known_carries_on_like_unclear():
    # test_001 traces: "let's go out this Saturday evening" labelled "Food & Drinks, activity not said" got
    # "ask what they'd like to do", and the agent asked "Who is 'we'?" instead of starting the plan
    first = routing.plan_line(f(d("any_food_and_drinks", 0.9)))
    assert first.startswith("Outing: Food & Drinks") and "activity not said" in first and routing.CARRY_ON in first
    assert routing.ASKED_ONCE in routing.plan_line(f(d("any_food_and_drinks", 0.9), asked=True))   # never twice


def test_every_activity_says_whether_it_involves_food():
    from app.registry import outings
    acts = {k: a.facts.get("food") for k, a in outings.load().items()}
    assert len(acts) == 32 and set(acts.values()) == {"yes", "maybe", "no"}
    assert acts["restaurant_meal"] == "yes" and acts["everyone_brings_cooks_potluck_bbq_cook_together"] == "yes"
    assert acts["museum_gallery_exhibit"] == "no" and acts["bar"] == "maybe"
