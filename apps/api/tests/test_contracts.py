"""Design contracts for the whole tool layer and prompt (docs/AGENT_FIX_PLAN.md), checked across EVERY tool and prompt
file, so a new tool or line that breaks a rule fails here instead of in a scenario weeks later. No LLM, no database.

A rule today's code still breaks is marked xfail(strict) with the batch that fixes it: once fixed, the marker has to
come off (strict makes an unexpected pass fail too).
"""

import inspect
import re
from collections import Counter
from pathlib import Path

import pytest

from app.agents.tools import ALL_TOOLS

API = Path(__file__).resolve().parents[1]
PROMPTS = API / "app" / "agents" / "prompts"
PROMPT_FILES = sorted(PROMPTS.glob("*.md")) + sorted((PROMPTS / "strategy").glob("*.md"))
TOOL_NAMES = {t.name for t in ALL_TOOLS}

# Where the model reads tool results and status texts from
RESULT_SOURCES = [API / "app" / "agents" / f for f in ("tools.py", "plan_context.py", "plan_status.py", "runner.py")] + \
    [API / "app" / "persistence" / f for f in ("confirmations.py", "plan_edits.py", "plan_suggestions.py", "rsvp.py",
                                               "availability.py", "plans.py")] + \
    [API / "app" / "services" / f for f in ("booking_flow.py", "plan_availability.py", "venue_scout.py")] + \
    sorted((API / "app" / "memory").glob("*.py"))


def _visible(path: Path) -> str:
    """A prompt file as the model reads it (HTML comments removed)."""
    return re.sub(r"<!--.*?-->", "", path.read_text(), flags=re.S)


# ── Rule 2: code decides; the model never asserts a "yes" ──────────────────────────────────────────────────────────

MODEL_SET_YES = {"confirmed", "accept_cancellation_policy", "with_booking", "confirm_invite"}


@pytest.mark.xfail(strict=True, reason="batch 1: every yes goes through confirmations.gate; the flags are removed")
def test_no_tool_takes_a_yes_from_the_model():
    flagged = {t.name: sorted(MODEL_SET_YES & set(inspect.signature(t.func).parameters)) for t in ALL_TOOLS}
    assert {k: v for k, v in flagged.items() if v} == {}


# ── Rule 1 / 6: the prompt describes the tools that exist ──────────────────────────────────────────────────────────

@pytest.mark.xfail(strict=True, reason="batch 6: tools.md becomes a one-line map of every tool (switch_plan is missing)")
def test_tools_md_lists_every_tool():
    named = set(re.findall(r"\b([a-z]+(?:_[a-z]+)+):", _visible(PROMPTS / "tools.md")))
    assert TOOL_NAMES - named == set()


def test_no_prompt_names_a_tool_that_no_longer_exists():
    gone = {"search_restaurants", "set_plan_area"}                    # renamed or removed agent tools
    found = {f.name: sorted(gone & set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", _visible(f)))) for f in PROMPT_FILES}
    assert {k: v for k, v in found.items() if v} == {}


def test_every_tool_named_like_a_tool_in_tools_md_exists():
    listed = set(re.findall(r"^- ([a-z]+(?:_[a-z]+)+):", _visible(PROMPTS / "tools.md"), flags=re.M))
    assert listed - TOOL_NAMES == set()


# ── Rule 5: facts and the next step, never "reply now and stop" ───────────────────────────────────────────────────

REPLY_NOW = [r"\bTell the (person|speaker|organizer|user)\b", r"\bRead this (back|suggestion back)\b",
             r"\bShow the person\b", r"\bAsk the organizer\.", r"\btell them\b"]


@pytest.mark.xfail(strict=True, reason="batch 5: results carry facts and a next step, not reply-now instructions")
def test_no_tool_text_tells_the_model_to_reply_now():
    hits = []
    for path in RESULT_SOURCES:
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if any(re.search(p, line) for p in REPLY_NOW):
                hits.append(f"{path.relative_to(API)}:{n}: {line.strip()[:90]}")
    assert hits == []


# ── Rule 6: nothing said twice ─────────────────────────────────────────────────────────────────────────────────────

def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"^[-\d.\s]+", "", line)).strip().lower()


def test_no_prompt_line_is_repeated():
    lines = [_norm(ln) for f in PROMPT_FILES for ln in _visible(f).splitlines()]
    repeated = [ln for ln, n in Counter(ln for ln in lines if len(ln) > 50).items() if n > 1]
    assert repeated == []
