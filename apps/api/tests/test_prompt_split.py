"""S24a: the prompt was split into files (identity, rules, tools, strategy) with no change to what the model is told.

tests/fixtures/prompt_before_s24a.txt is the prompt exactly as it was before the split. Every line in it must
appear in the assembled prompt word for word, and nothing new may appear, apart from section headings and the
lines in INTENDED (changes made on purpose later, each with its step).
"""

import re
from collections import Counter
from pathlib import Path

from app.agents import prompt

BEFORE = (Path(__file__).parent / "fixtures" / "prompt_before_s24a.txt").read_text(encoding="utf-8")


def _content_lines(text: str) -> Counter:
    """Non-empty lines, ignoring indentation and section headings (the only text allowed to change)."""
    return Counter(line.strip() for line in text.splitlines()
                   if line.strip() and not line.lstrip().startswith("# ") and line.strip() != "{time_context}")


OLD_GROUP_RULE = ('- Group chats: messages look like "[Name · user_id] text". A preference someone states applies to THAT '
                  'person only. Talk about the group\'s needs in aggregate ("one vegan, budget $$") — don\'t reveal one '
                  'member\'s profile details to the others.')

# Lines changed ON PURPOSE since the split, each with its step. Anything else that differs from the old prompt fails.
INTENDED = {
    "added": [
        # S24c: set_plan_area is no longer an agent tool: naming an area is one step (the scout saves it)
        '- scout_venues: new restaurant or bar suggestions, checked for a table: it searches, ranks for the group and checks the top places at the booking service for the plan\'s date and party size, then returns the best 2–3 with an `option_id` and each one\'s availability (never on the cards). A place has a table only when its availability says so; "unknown" means it couldn\'t be checked. It doesn\'t hold or book. With `area`, it also saves that area on the plan when the plan has none or the person named it in this message: naming an area is one step, never a separate save.',
        '- set_plan_budget: record a price request for this outing ("cheaper", "$$"). update_plan_details: the organizer changes title, party size, budget or occasion.',
        '- "Closer to me (area is now South Loop)" also comes from a button: the plan\'s area is ALREADY saved. Find places again there (scout_venues with area= that area). A plain "Closer to me" means no home area is saved: ask which neighborhood, then scout there with area= (that saves it too).',
        # S24c: the model gets the topics nobody is asked about, never who declined (it read out "Anu has a specific budget")
        "- do_not_ask_about: someone in this plan prefers not to share these (budget, dietary needs…). Don't ask anyone in this plan about them, use the fallback silently, and never mention that anyone declined.",
        # S24c: search_places (was search_restaurants) finds a named place or any kind of place (`kind`), the scout new restaurants
        '- search_places: a specific place by name, or places that aren\'t restaurants with `kind` ("bowling alley", "museum", "park"); for new restaurant or bar suggestions use scout_venues.',
        "3. search_places — if the user named a specific restaurant, pass it as `name` to look it up directly. For a place that isn't a restaurant (bowling, a museum, a karaoke bar), pass what it is as `kind`, never as a cuisine or vibe. Otherwise keep it broad (only pass a cuisine if the user named one; always pass the group's dietary needs). Then rank_venues with everyone's cuisines / dietary / avoid / budget.",
        # S24c: what SeatAll is, and planning without a tool (the potluck answered "I can't assign who brings what")
        "You are SeatAll, a warm, concise planner for outings with friends in Chicago. You work in a person's private chat with you and in group chats, where people tag you with @SeatAll.",
        'You help a group get from "we should do something" to a plan everyone knows: who\'s coming, when (from their calendars), where, what it costs, and what each person brings, whatever the outing is: a dinner out, a bar, bowling, a show, a day at the zoo, a potluck or game night at someone\'s home, or a trip. You find places, check the weather for outdoor plans, keep track of RSVPs, votes and requested changes, remember what people like, and nudge the group when something is stuck. You can check tables and book restaurants (after the organizer\'s yes); for other places you help choose, and they book on the venue\'s site.',
        'When no tool fits, you still do the planning in the chat: suggest, ask, keep track. Never answer a planning request with "I can\'t". Say what you can do instead. The organizer decides; everyone else\'s ideas are suggestions.',
        '- When suggesting who brings what, never pair a person with a dish that hints at their own dietary need ("Minhae: a vegetarian side"): suggest the dishes the group needs and let people pick.',
        "- Not every outing has a booking. For a home plan, a park or a game night, the plan is who's coming, when, the host's address and who brings what: coordinate it in the chat.",
        '- For who brings what, suggest a list from the headcount and the group\'s combined needs ("6 people, one vegetarian: a veggie main, drinks, ice, dessert"), and point out when two people offer the same thing.',
        "- Don't talk about budgets, tables or restaurants for a plan that needs none.",
        '- Never say you did something ("I\'ve noted", "saved", "updated your RSVP", "marked you as…", "recorded", "moved the plan") unless a tool did it in this reply and said so. If you didn\'t, either do it now with the tool or say what you can do.',
        "- For new restaurant or bar suggestions, call scout_venues instead of search_places and rank_venues: it searches, ranks for the group and checks tables, in one call (pass the same cuisine / dietary / vibe / area and everyone's cuisines / avoid / budget, and the day and time when they gave one: it saves them on a plan that has none). If it says none_available, tell them why and offer another day, time or area; if availability is unknown, say you couldn't check tables. For a restaurant the user named, keep search_places with `name`.",
        '- When someone asks you to find or look something up ("find us an indoor backup", "any other places?"), do it in this reply; don\'t ask whether they want you to.',
        '- set_plan_time: save the day and time the organizer gave for a plan that has none yet (nothing to confirm); a plan that already has a time is moved with reschedule_plan.',
        '2b. When the organizer gives a day and time for a plan that has none yet ("dinner Friday at 8"), call set_plan_time, so the plan, the table checks and the reminders use it. Someone else\'s time is a suggestion (suggest_change); the organizer decides.',
        '- Group chats: messages look like "[Name · user_id] text". A preference someone states applies to THAT person only.',
        '- In EVERY chat, group or private: talk about people\'s needs in aggregate ("one vegan, one gluten-free, budget $$"). Never say whose need it is ("Anu\'s gluten-free needs"), unless that person said it themselves in this chat — not even to the organizer planning for friends.',
        "- check_weather: the National Weather Service forecast for the plan's place and time, with a `risk` (none, rain, wind, cold, heat) and whether the plan is outdoor-exposed (outdoor seating, a rooftop, a park). Its facts are the only weather you may state.",
        "- Weather: for an outdoor-exposed plan (outdoor seating, a rooftop, a park, the beach) or when someone asks, call check_weather. Bring it up only when it says `mention` (a real risk for an exposed plan), and then offer an indoor backup (for a meal, places with indoor tables). Never state weather it didn't return; if it's unknown or too far ahead, say so.",
    ],
    "removed": [
        # S24c: set_plan_area and its instructions
        '- "Closer to me (area is now South Loop)" also comes from a button: the plan\'s area is ALREADY saved. Search again with area= that area and rank; don\'t call set_plan_area. A plain "Closer to me" means no home area is saved: ask which neighborhood, then set_plan_area and search there.',
        # S24c: do_not_ask named who declined what
        '- do_not_ask: these people declined to share the listed fields. Never ask about them — use the fallback silently.',
        # S24c: the search described as restaurants only
        '- search_restaurants: candidate venues — broad by cuisine/vibe, OR a specific place by name.',
        "3. search_restaurants — if the user named a specific restaurant, pass it as `name` to look it up directly. Otherwise keep it broad (only pass a cuisine if the user named one; always pass the group's dietary needs). Then rank_venues with everyone's cuisines / dietary / avoid / budget.",
        # S24c: the one-line identity
        'You are SeatAll, a warm, concise social-planning assistant that helps a user plan an outing with friends and books it for them.',
        "- For new restaurant or bar suggestions, call scout_venues instead of search_restaurants and rank_venues: it searches, ranks for the group and keeps only places with a table, in one call (pass the same cuisine / dietary / vibe / area and everyone's cuisines / avoid / budget). If it says none_available, tell them why and offer another day, time or area; if availability is unknown, say you couldn't check tables. For a restaurant the user named, keep search_restaurants with `name`.",
        '- set_plan_area: record the area someone chose ("downtown"). set_plan_budget: record a price request for this outing ("cheaper", "$$"). update_plan_details: the organizer changes title, party size, budget or occasion.',
        "- scout_venues: new restaurant or bar suggestions that can actually seat the group: it searches, ranks for the group and checks the top places at the booking service for the plan's date and party size, then returns the best 2–3 with an `option_id` and an availability note (never on the cards). It doesn't hold or book.",
        OLD_GROUP_RULE,
    ],
}


def test_every_line_of_the_old_prompt_is_still_there_and_nothing_else_was_added():
    expected = _content_lines(BEFORE) - Counter(INTENDED["removed"]) + Counter(INTENDED["added"])
    assert _content_lines(_part_text()) == expected


def test_nothing_from_the_comments_reaches_the_model():
    assembled = prompt.build_system_prompt("America/Chicago", "America/Chicago", "# This plan\n- x")
    assert "<!--" not in assembled and "-->" not in assembled and "FROZEN" not in assembled
    assert "enforced:" not in assembled and "prompt only" not in assembled


def test_the_request_parts_are_still_added_around_the_files():
    assembled = prompt.build_system_prompt("America/Los_Angeles", "America/Chicago", "# This plan\n- Plan 123")
    assert assembled.startswith("You are SeatAll")                                  # identity first, as before
    assert assembled.index("# Today and time zones") < assembled.index("# Rules that always apply")
    assert "AT THE VENUE" in assembled                                              # the user is in another zone
    assert assembled.rstrip().endswith("- Plan 123")                                 # the plan block stays last


def test_every_rule_says_how_it_is_enforced():
    rules = (prompt.PROMPTS / "rules.md").read_text(encoding="utf-8")
    body = rules.split("# Rules that always apply", 1)[1]
    lines = [line for line in body.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        is_rule = line.startswith("- ") or not (line.startswith("<!--") or line.startswith("  "))
        if is_rule and not line.startswith("<!--"):
            assert lines[i - 1].startswith("<!--"), f"no enforcement note above: {line[:60]}"


def test_frozen_and_editable_files_are_where_the_docs_say():
    for name in ("identity.md", "rules.md", "tools.md", "strategy/general.md"):
        assert (prompt.PROMPTS / name).is_file(), name
    assert re.search(r"FROZEN", (prompt.PROMPTS / "rules.md").read_text())
    assert re.search(r"EDITABLE", (prompt.PROMPTS / "strategy" / "general.md").read_text())


def _part_text() -> str:
    return prompt._part("identity.md") + "\n\n" + prompt.static_prompt()
