"""S24a: the prompt was split into files (identity, rules, tools, strategy) with no change to what the model is told;
S24c batch 6: the prompt was rewritten on purpose (approved by Beste, 2026-10-25).

tests/fixtures/prompt_after_batch6.txt is the approved text (the S24a original, prompt_before_s24a.txt, is kept for
the record). Every line in it must appear in the assembled prompt word for word, and nothing new may appear, apart
from section headings and the lines in INTENDED (changes made on purpose later, each with its step).
"""

import re
from collections import Counter
from pathlib import Path

from app.agents import prompt

BEFORE = (Path(__file__).parent / "fixtures" / "prompt_after_batch6.txt").read_text(encoding="utf-8")


def _content_lines(text: str) -> Counter:
    """Non-empty lines, ignoring indentation and section headings (the only text allowed to change)."""
    return Counter(line.strip() for line in text.splitlines()
                   if line.strip() and not line.lstrip().startswith("# ") and line.strip() != "{time_context}")


# Lines changed ON PURPOSE since the split, each with its step. Anything else that differs from the old prompt fails.
INTENDED = {
    "added": [
        # The events tool (the `events` branch: events come from the stored list, read-only; Anu asked for it, tools.md owner to confirm)
        '- search_events: what\'s on in Chicago (concerts, comedy, festivals, free events, get-togethers, food events) from the stored events list: by dates, `free_only`, category, keywords, area, or a `mood` (a feel in words: "cozy date night"). Up to 6 events, each with when, venue, price, a link and who listed it (`listed_by`); `confirmed: false` ones come from a single post. The person sees the events as cards (when, venue, price, how well it fits the group, ticket link, who listed it), so your reply is a short lead-in and one line per event: its name, when, and `fits` when you have it; don\'t paste links or addresses (give a link only if asked, copied exactly), and name a source only from `listed_by`: never guess one. They are suggestions with a link: nothing is booked from here; when the group picks one, use choose_event. Never state an event, date or price that this did not return.',
        "- choose_event: the group wants to go to one of the events search_events returned (pass its `id`): it is saved on the plan as an option with vote buttons, and the plan's time becomes the event's start when the organizer is speaking and the plan has none. Events are never booked: they get tickets or sign up on the event's link.",
        # The chat's vote reminder (Beste approved the tools.md line, 2026-10-26)
        '- remind_to_vote: send the "Remind to vote" alert (organizer only, only when they ask for it): everyone in the plan who hasn\'t voted gets a bell alert, the chat gets one line with counts only, at most once an hour.',
        '- The organizer asking to remind people to vote ("remind everyone to vote", "nudge the others") -> remind_to_vote; never send one unasked.',
        # A proposal is said as one, a done action as done (Beste approved the wording, 2026-10-27)
        '- A result with `needs_confirmation` is a proposal: say what you can do ("I can book…", "I\'d move…"), never as if it\'s done.',
        '- Once a tool says it\'s done (`booked: true`, cancelled, moved), say plainly that it\'s done, with the confirmation code when there is one.',
        # After a change, carry on (Beste, 2026-10-27: "after a change, carry on with what the person was doing")
        '- After a change, carry on with what the person was doing: a booking waiting at the old time is offered at a time the place has at the new one (`tables_at_new_time`), or at another place.',
        # The vote rule (Beste, 2026-10-26): one vote, the top choice, a tie is fine
        '- To book, the place needs at least one vote and must be the top choice (a tie for the top is fine). Anyone in the plan can vote, the organizer too, at any time; nobody has to wait for everyone. When booking is refused for that (no_votes, not_top_choice), say so in a few words.',
        '- A "Heads up" in the summary (people haven\'t answered yet): say it plainly; it doesn\'t stop the booking.',
        # 6b run: "before anything else" back as its own line (routing off skipped resolve_participants)
        '- Call resolve_participants before anything else whenever people, a friend or a group are named, and in a group chat whenever someone says "us", "we" or "let\'s go out" (that means the group in this chat: don\'t ask who\'s joining).',
        "- In a private chat, when the plan is for more than one person but nobody is named, ask who's coming first (a named restaurant is no exception): you need them to check calendars and send reminders.",
        # A1 outing ideas (readiness plan P3; Beste approves the wording with the A1 commit, 2026-11-02)
        '- When the outing block has "Ideas" (no outing named yet), the reply names one or two of them, also when it proposes a time: a time alone leaves the group with nothing to say yes to.',
        # A5 why a place doesn't work (readiness plan P3; Beste asked for no fixed reason list, 2026-11-02)
        '- note_why_not: the speaker says why one of the plan\'s options doesn\'t work for them ("too far for me", "no parking"): keeps their reason as a short phrase in their own terms, so SeatAll learns what they tend to turn down. Their own reason only; never dietary or health needs. It changes nothing in the plan.',
        "- When someone says why a place doesn't work for them, note_why_not for that place with their reason in a few of their own words, then carry on (another option, or search again).",
        # A separate plan in the same chat (2026-11-09: a "separate brunch" was saved into the open birthday plan)
        "- start_new_plan: a separate plan in this chat for a different outing; the open plan stays exactly as it is, and the rest of this turn is about the new one.",
        '- Someone brings up a different outing while a plan is open (another occasion, activity or day: "brunch on Sunday" during a birthday plan): ask once whether it changes this plan or is a separate one, unless they already said. A separate one -> start_new_plan, then plan it as usual (who\'s coming first); the other plan stays as it was.',
        # The wrong day (Beste, 2026-11-15: "cancel Friday's booking" on a Thursday booking -> ask first, then the summary)
        'The server decides who may do what. Each result says what happened (`status`) and, when it is certain, what comes next (`next_step`). A yes is needed only where money or other people\'s agreement is at stake (booking, cancelling a booking or the plan, moving the time, handing the plan over): the first call returns a summary, and the person\'s own yes in their next message carries out exactly that. When what they name doesn\'t match the plan (a day, time or place it doesn\'t have: "cancel Friday\'s booking" when the booking is Thursday), make no call yet: say what the plan really has and ask whether they mean it, and make the call that returns the summary only after they confirm.',
    ],
    "removed": [
        "The server decides who may do what. Each result says what happened (`status`) and, when it is certain, what comes next (`next_step`). A yes is needed only where money or other people's agreement is at stake (booking, cancelling a booking or the plan, moving the time, handing the plan over): the first call returns a summary, and the person's own yes in their next message carries out exactly that.",
        '- A "Heads up" in the summary (people haven\'t answered, most votes went elsewhere): say it plainly and let the organizer decide; votes are advisory.',
        '- With no plan yet: when people, a friend or a group are named, start with resolve_participants. In a group chat, "let\'s go out" / "us" / "we" means the group in this chat: resolve it right away, don\'t ask who\'s joining. In a private chat, when the plan is for more than one person but nobody is named, ask who\'s coming first (a named restaurant is no exception): you need them to check calendars and send reminders.',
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
