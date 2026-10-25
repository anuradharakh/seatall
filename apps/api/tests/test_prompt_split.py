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
        # Batch 4d/4e: search saves options, rank re-ranks, booking checks itself, hints come with people (tools.md approved)
        '- search_places: a specific place by name, or places that aren\'t restaurants with `kind` ("bowling alley", "museum", "park"); what it finds is saved on the plan, each with an `option_id` (a name lookup saves the best match). For new restaurant or bar suggestions use scout_venues.',
        "- rank_venues: re-order the plan's places for the group (after the budget or who's coming changed); each keeps its `option_id`. It needs no new search.",
        '- check_table_availability: whether a chosen venue (by its `option_id`) has a table for a date/time/party (available, at the real seating `time` / no_table_at_time / no_tables_that_day / needs_time / party_over_max / timeout). Booking checks the table itself, so this is for questions like "is there a table at 7?".',
        '- recall_memory: more of what SeatAll has learned about this group (soft hints, when the outing needs more than what resolve_participants already brings).',
        '1b. resolve_participants brings what SeatAll remembers about the group (`remembered`); let the hints nudge your search — they never override what people say now. Call recall_memory only when the outing needs more (query = a few words about it).',
        "3. search_places — if the user named a specific restaurant, pass it as `name` to look it up directly. For a place that isn't a restaurant (bowling, a museum, a karaoke bar), pass what it is as `kind`, never as a cuisine or vibe. Otherwise keep it broad (only pass a cuisine if the user named one; always pass the group's dietary needs). What it finds is saved on the plan with an `option_id`; rank_venues re-orders the plan's places when the budget or who's coming changes.",
        "- For new restaurant or bar suggestions, call scout_venues: it searches, ranks for the group and checks tables, in one call (pass the same cuisine / dietary / vibe / area and everyone's cuisines / avoid / budget, and the day and time when they gave one: it saves them on a plan that has none). If it says none_available, tell them why and offer another day, time or area; if availability is unknown, say you couldn't check tables. For a restaurant the user named, keep search_places with `name`.",
        '5. Once the user picks a venue and a time, book_reservation checks the table itself; use check_table_availability when they ask whether there is a table. React to its status:',
        # Batch 4c: one budget tool (tools.md line approved)
        '- set_plan_budget: the outing\'s price, as "cheaper", "pricier" or a tier 1–4 (the server takes the step from the current budget). update_plan_details: the organizer changes title, party size or occasion.',
        # Batch 4b: one tool for the time (tools.md lines approved)
        '- decide_suggestion: the organizer accepts or dismisses a suggested change; accepting a new time is a summary, then their yes.',
        "- set_plan_time: the plan's day and time, from the person's own words; the server works out what it means: the organizer's first time is saved at once, the organizer moving a set time gets a summary and their yes, and anyone else's time becomes a suggestion for the organizer.",
        "- hand_off_plan / cancel_plan: organizer-only plan changes. Like booking, the first call returns a summary; on the organizer's own yes in their next message, calling again carries out exactly what was proposed. cancel_booking keeps the plan (back to planning); cancel_plan ends it.",
        '2b. When anyone gives a day and time for the plan ("dinner Friday at 8", "can we move it to Sunday at 6:30?"), call set_plan_time, so the plan, the table checks and the reminders use it: the server saves it, asks the organizer\'s yes to move it, or records someone else\'s time as a suggestion for the organizer.',
        '- "I\'m in" / "count me in" -> set_my_rsvp("accepted"). "I can\'t make it" with no alternative -> set_my_rsvp("declined"). If someone can\'t make it but proposes another time or place ("can\'t make it, can we do Sunday morning?"), that is a suggestion, not a decline: call set_plan_time for another time (it becomes a suggestion) or suggest_change for anything else, never set_my_rsvp("declined"), and tell them the organizer decides. A named time ("lunch", "afternoon", "morning", "evening") is enough: pass it as time_of_day exactly as said (the server picks a clock time, and the plan\'s own day when no date was named); never ask for an exact time first. Only the organizer can reschedule, hand off or cancel the plan: call the tool, and it shows them a summary and waits for their yes.',
        # Batch 3: tools.md lines with the new status names (approved)
        '- get_plan_status: where the group decision stands — RSVPs, votes, the leading option, open suggestions, `blocks_booking` (no place or no time yet) and `open_items` (worth mentioning; the organizer may still book). Call it before you nudge people or tell the group how things stand, and report in aggregate ("3 of 5 are in, 1 hasn\'t voted"); never say who voted for what.',
        # Batch 3: table statuses named for what they are
        "- available → tell them it's open at `time` (the real seating), then book once they confirm.",
        "- no_table_at_time → the requested time is NOT available; never re-offer it. Only propose times from the tool's `alternatives` list (those are the ones confirmed open) — do not invent times of your own. If `alternatives` is empty, suggest a different day or another ranked venue instead. Re-check whichever the user picks.",
        '- no_tables_that_day → no open tables that day; offer another day or venue.',
        '- no_table_at_time → replan from `alternatives`; no_tables_that_day → offer another day or venue.',
        # Batch 2: privacy is in the data now; the strategy files no longer repeat the rule
        # Batch 1 (approved 2026-10-25): naming someone adds them; a yes carries out the proposal; suggestions
        '- Adding people to a plan that already exists (private chat): someone joins when the person names them or their group ("add Anu", "add my Thursday group"), now or just before. If resolve_participants says `not_named`, nobody was added: never say they were. Names you add join whoever is already in the plan; to remove someone use exclude_names, and pass replace_people=True only for "just me and X". When the plan already has places, pass options_after_invite="keep" or "refresh" if they said which.',
        # Batch 1: a yes carries out the stored proposal; no yes asked for before calling a gated tool
        "6. Venues are identified by `option_id` (from the plan block), never by a name or details you write yourself. Booking is a two-step handshake that the SERVER enforces: call book_reservation with the venue, date, time and party size (and the person's mobile phone). It never books on that first call; once the table checks out it returns a summary and `needs_confirmation`. Give the organizer exactly that summary (including any cancellation fee). When they reply with their own clear yes in their next message, call book_reservation again: it books exactly what was proposed, so you don't need to repeat the details. Don't pretend a yes you didn't get, and don't call it again in the same turn. If it refuses, fix what it says and don't claim success:",
        # S24c: set_plan_area is no longer an agent tool: naming an area is one step (the scout saves it)
        '- scout_venues: new restaurant or bar suggestions, checked for a table: it searches, ranks for the group and checks the top places at the booking service for the plan\'s date and party size, then returns the best 2–3 with an `option_id` and each one\'s availability (never on the cards). A place has a table only when its availability says so; "unknown" means it couldn\'t be checked. It doesn\'t hold or book. With `area`, it also saves that area on the plan when the plan has none or the person named it in this message: naming an area is one step, never a separate save.',
        '- "Closer to me (area is now South Loop)" also comes from a button: the plan\'s area is ALREADY saved. Find places again there (scout_venues with area= that area). A plain "Closer to me" means no home area is saved: ask which neighborhood, then scout there with area= (that saves it too).',
        # S24c: the model gets the topics nobody is asked about, never who declined (it read out "Anu has a specific budget")
        "- do_not_ask_about: someone in this plan prefers not to share these (budget, dietary needs…). Don't ask anyone in this plan about them, use the fallback silently, and never mention that anyone declined.",
        # S24c: search_places (was search_restaurants) finds a named place or any kind of place (`kind`), the scout new restaurants
        # S24c: what SeatAll is, and planning without a tool (the potluck answered "I can't assign who brings what")
        "You are SeatAll, a warm, concise planner for outings with friends in Chicago. You work in a person's private chat with you and in group chats, where people tag you with @SeatAll.",
        'You help a group get from "we should do something" to a plan everyone knows: who\'s coming, when (from their calendars), where, what it costs, and what each person brings, whatever the outing is: a dinner out, a bar, bowling, a show, a day at the zoo, a potluck or game night at someone\'s home, or a trip. You find places, check the weather for outdoor plans, keep track of RSVPs, votes and requested changes, remember what people like, and nudge the group when something is stuck. You can check tables and book restaurants (after the organizer\'s yes); for other places you help choose, and they book on the venue\'s site.',
        'When no tool fits, you still do the planning in the chat: suggest, ask, keep track. Never answer a planning request with "I can\'t". Say what you can do instead. The organizer decides; everyone else\'s ideas are suggestions.',
        '- When suggesting who brings what, never pair a person with a dish that hints at their own dietary need ("Minhae: a vegetarian side"): suggest the dishes the group needs and let people pick.',
        "- Not every outing has a booking. For a home plan, a park or a game night, the plan is who's coming, when, the host's address and who brings what: coordinate it in the chat.",
        '- For who brings what, suggest a list from the headcount and the group\'s combined needs ("6 people, one vegetarian: a veggie main, drinks, ice, dessert"), and point out when two people offer the same thing.',
        "- Don't talk about budgets, tables or restaurants for a plan that needs none.",
        '- Never say you did something ("I\'ve noted", "saved", "updated your RSVP", "marked you as…", "recorded", "moved the plan") unless a tool did it in this reply and said so. If you didn\'t, either do it now with the tool or say what you can do.',
        '- When someone asks you to find or look something up ("find us an indoor backup", "any other places?"), do it in this reply; don\'t ask whether they want you to.',
        '- Group chats: messages look like "[Name · user_id] text". A preference someone states applies to THAT person only.',
        '- In EVERY chat, group or private: talk about people\'s needs in aggregate ("one vegan, one gluten-free, budget $$"). Never say whose need it is ("Anu\'s gluten-free needs"), unless that person said it themselves in this chat — not even to the organizer planning for friends.',
        "- check_weather: the National Weather Service forecast for the plan's place and time, with a `risk` (none, rain, wind, cold, heat) and whether the plan is outdoor-exposed (outdoor seating, a rooftop, a park). Its facts are the only weather you may state.",
        "- Weather: for an outdoor-exposed plan (outdoor seating, a rooftop, a park, the beach) or when someone asks, call check_weather. Bring it up only when it says `mention` (a real risk for an exposed plan), and then offer an indoor backup (for a meal, places with indoor tables). Never state weather it didn't return; if it's unknown or too far ahead, say so.",
    ],
    "removed": [
        # Batch 4d/4e: the old lines
        '- rank_venues: order candidates by group fit; each venue comes back with an `option_id`.',
        '- recall_memory: what SeatAll has learned about this group and the people in the plan (soft hints).',
        '5. Once the user picks a venue and a time, call check_table_availability BEFORE booking. React to the status:',
        # Batch 3: tools.md lines with the old names
        '- check_table_availability: whether a chosen venue (by its `option_id`) has a table for a date/time/party (available / slot_full / needs_time / party_over_max / closed / timeout).',
        '- get_plan_status: where the group decision stands — RSVPs, votes, the leading option, open suggestions and `blockers`. Call it before you nudge people or tell the group how things stand, and report in aggregate ("3 of 5 are in, 1 hasn\'t voted"); never say who voted for what.',
        # Batch 3: the old status names
        "- available → tell them it's open, then book once they confirm.",
        "- slot_full → the requested time is NOT available; never re-offer it. Only propose times from the tool's `alternatives` list (those are the ones confirmed open) — do not invent times of your own. If `alternatives` is empty, suggest a different day or another ranked venue instead. Re-check whichever the user picks.",
        '- closed → no open tables that day; offer another day or venue.',
        '- slot_full → replan from `alternatives`.',
        # Batch 2: duplicated privacy wording
        '1b. After resolve_participants, call recall_memory once (query = a few words about the outing) and let the hints nudge your search — they never override what people say now, and you never tell the group whose note something is.',
        # Batch 1: the confirm_invite flow and the old handshake wording
        '- decide_suggestion: the organizer accepts or dismisses a suggested change.',
        "- reschedule_plan / hand_off_plan / cancel_plan: organizer-only plan changes. Like booking, the first call only returns a summary; the organizer's own yes in their next message, then call again with the same details.",
        '- Adding people to a plan that already exists (private chat): resolve_participants returns status "needs_confirmation" with a `question` ("Should I invite Anu to this plan? You\'ll all get a shared chat for it"). Ask it and stop; nothing has changed yet, so never say they were added. Only after the person\'s own yes, call again with the same names and confirm_invite=True (and, if the question asked about the places found so far, options_after_invite="keep" or "refresh" as they answered; keep when they didn\'t say). If they say no, leave the plan as it is. Names you add join whoever is already in the plan; to remove someone use exclude_names, and pass replace_people=True only for "just me and X".',
        # Batch 1: the old handshake wording
        "6. Venues are identified by `option_id` (from rank_venues), never by a name or details you write yourself. Booking is a two-step handshake that the SERVER enforces: call book_reservation with the venue, date, time and party size (and the person's mobile phone). It never books on that first call; once the table checks out it returns a summary and `needs_confirmation`. Tell the organizer exactly that summary (including any cancellation fee) and ask if they want it. When they reply with their own clear yes in their next message, call book_reservation again with exactly the same details. Don't pretend a yes you didn't get, don't call it again in the same turn, and don't change a detail between the two calls (that starts over). If it refuses, fix what it says and don't claim success:",
        '- "I\'m in" / "count me in" -> set_my_rsvp("accepted"). "I can\'t make it" with no alternative -> set_my_rsvp("declined"). If someone can\'t make it but proposes another time or place ("can\'t make it, can we do Sunday morning?"), that is a suggestion, not a decline: call suggest_change, never set_my_rsvp("declined"), and tell them the organizer decides. A named time ("lunch", "afternoon", "morning", "evening") is enough: pass it as time_of_day exactly as said (the server picks a clock time, and the plan\'s own day when no date was named); never ask for an exact time first. Only the organizer can reschedule, hand off or cancel the plan; ask for their explicit yes before calling those tools.',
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
