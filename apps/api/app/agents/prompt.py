# app/agents/prompt.py
# Builds the orchestrator's system prompt: the files in app/agents/prompts/ (the invariants in rules.md, the
# strategy in strategy/) plus this turn's time context and plan block. Don't drop a rule without a reason.

import re
from functools import lru_cache
from pathlib import Path

from app.services import clock

# The prompt text lives in app/agents/prompts/ (decision S24a), split by who may change it:
#   identity.md, rules.md, tools.md   FROZEN: who SeatAll is, the rules that protect people, what each tool does
#   strategy/                         EDITABLE: how to plan well (a prompt optimizer, GEPA, may change this only)
# Comments (<!-- ... -->) note how each rule is enforced and never reach the model. The parts that change per
# request (time context, plan block) are built here in Python.
PROMPTS = Path(__file__).parent / "prompts"
_COMMENT = re.compile(r"<!--.*?-->\n?", re.S)


@lru_cache(maxsize=None)
def _part(name: str) -> str:
    """One prompt file, without its comments."""
    text = _COMMENT.sub("", (PROMPTS / name).read_text(encoding="utf-8"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def static_prompt(sections: list[str] | None = None, restaurants: str = "full") -> str:
    """Rules, tools, then strategy: general.md, the restaurant flow (restaurants.md: finding places; tables.md:
    checking a table and booking), plus the outing's sections (strategy/<section>.md) in live routing mode (S24b).
    `restaurants` is live routing's restaurant level (S24b2): "search" leaves tables.md out, "none" both, and
    tools.md then drops the lines of the tools that are not bound. With the defaults it is exactly the prompt of
    S24a."""
    from app.agents.tools import left_out
    names = ["rules.md", "tools.md", "strategy/general.md"]
    names += {"none": [], "search": ["strategy/restaurants.md"]}.get(restaurants, ["strategy/restaurants.md", "strategy/tables.md"])
    names += [f"strategy/{s}.md" for s in (sections or []) if (PROMPTS / "strategy" / f"{s}.md").is_file()]
    unbound = left_out({"restaurants": restaurants})
    return "\n\n".join(_tools_without(unbound) if n == "tools.md" and unbound else _part(n) for n in names)


def _tools_without(names: tuple[str, ...]) -> str:
    """tools.md without the lines of tools that are not bound (S24b2); every other line unchanged."""
    return "\n".join(line for line in _part("tools.md").splitlines()
                     if not any(line.startswith(f"- {name}:") for name in names))


def _time_context(user_tz: str, venue_tz: str) -> str:
    """The clock facts for this turn.

    Computed per request, never at import — a long-running server must not keep
    telling the model the date it booted on.
    """
    user_day = clock.describe_day(user_tz)
    venue_day = clock.describe_day(venue_tz)
    venue_label = clock.abbrev(venue_tz)

    lines = [
        "# Today and time zones",
        f"- Today is {user_day} where the user is ({user_tz}).",
    ]

    if user_tz != venue_tz:
        lines.append(
            f"- The outing is in Chicago ({venue_tz}), where it is currently "
            f"{venue_day}. The user is NOT in the venue's time zone right now."
        )
        lines.append(
            f"- A CLOCK TIME the user gives (\"7pm\", \"at 8\") means that time AT THE "
            f"VENUE ({venue_label}) — they will be there in person. Never convert it "
            f"to their current local time, and never re-state it as a different number."
        )
        lines.append(
            f"- A DAY WORD (\"today\", \"tomorrow\", \"this Friday\", \"next Thursday\") "
            f"means the day on the USER'S calendar ({user_tz}), not the venue's: the "
            f"server works it out on their calendar."
        )
        if not clock.same_calendar_day(user_tz, venue_tz):
            lines.append(
                f"- CAUTION: the user's calendar and the venue's calendar are on "
                f"DIFFERENT DAYS at this moment. A bare \"today\"/\"tomorrow\" is "
                f"ambiguous — confirm the explicit date (e.g. \"Thursday the 2nd?\") "
                f"before you check availability or book."
            )
        lines.append(
            f"- When you state a time back to the user, name the zone "
            f"(\"7:00 PM {venue_label}\") so there is no doubt which clock you mean."
        )
    else:
        lines.append(
            f"- The outing is in Chicago ({venue_tz}), the same zone the user is in, "
            f"so times need no conversion. Clock times mean venue local time."
        )

    lines.append(
        "- Days: pass a day to the tools as the person said it (\"Friday\", \"next Friday\", \"tomorrow\", "
        "\"the 24th\"), or as YYYY-MM-DD; the server works out the date, and tells you when one is ambiguous (ask "
        "them once). When you say a day back, give its date (\"Friday, Oct 23\")."
    )
    return "\n".join(lines)


OUTING_SECTIONS = ("food_drinks", "things_to_do", "celebrations", "hangouts")


def build_system_prompt(user_tz: str, venue_tz: str, plan_context: str = "", routing: dict | None = None,
                        message: str | None = None) -> str:
    """The system prompt for one turn, with that turn's clocks resolved and the plan's real state. `message` is the
    person's own message: the day it names is worked out here, in code, and stated in the Today section.

    `routing` (live routing mode only, app/agents/routing.py) adds the outing's strategy sections and its lines
    (what, where, occasion) before the plan block, and may leave (part of) the restaurant flow out ("restaurants": "search" or "none").
    Without it the prompt is unchanged."""
    routing = routing or {}
    # With no outing picked (routing off, shadow, or on with nothing certain), every outing file is in the prompt:
    # routing off used to leave them all out, so a memorial had no tone guidance (batch 6). They are short and the
    # same every turn, so they are cached; routing on picks the ones for the outing.
    sections = routing.get("sections") or list(OUTING_SECTIONS)
    prompt = "\n\n".join([_part("identity.md"), _time_context(user_tz, venue_tz), static_prompt(sections, routing.get("restaurants", "full"))])
    if routing.get("line"):
        prompt += "\n\n# The outing\n- " + routing["line"]
    prompt += "\n\n" + plan_context if plan_context else ""
    # Last, after the plan block (which changes every turn anyway), so the long unchanging start of the prompt can
    # still be cached: the day this message names, worked out in code, so the model never does the arithmetic.
    from app.services.time_text import explain_day
    said = explain_day(message, clock.today_in(user_tz), clock.now_in(user_tz).strftime("%H:%M")) if message else None
    return prompt + (f"\n\n# The day in this message\n- {said}" if said else "")