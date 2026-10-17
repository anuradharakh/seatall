"""S24a: the prompt was split into files (identity, rules, tools, strategy) with no change to what the model is told.

tests/fixtures/prompt_before_s24a.txt is the prompt exactly as it was before the split. Every line in it must
appear in the assembled prompt word for word, and nothing new may appear, apart from section headings.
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


def test_every_line_of_the_old_prompt_is_still_there_and_nothing_was_added():
    after = _part_text()
    assert _content_lines(after) == _content_lines(BEFORE)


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
