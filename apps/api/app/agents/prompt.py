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


def static_prompt(sections: list[str] | None = None, restaurants: bool = True) -> str:
    """Rules, tools, then strategy: general.md, the restaurant flow (restaurants.md), plus the outing's sections
    (strategy/<section>.md) in live routing mode (S24b). `restaurants=False` leaves the restaurant flow out: only
    live routing asks for that, when it is confident the plan is not about food or drinks (S24b2). With the
    defaults it is exactly the prompt of S24a."""
    names = ["rules.md", "tools.md", "strategy/general.md"] + (["strategy/restaurants.md"] if restaurants else [])
    names += [f"strategy/{s}.md" for s in (sections or []) if (PROMPTS / "strategy" / f"{s}.md").is_file()]
    return "\n\n".join(_part(n) if restaurants or n != "tools.md" else _tools_without_restaurants() for n in names)


def _tools_without_restaurants() -> str:
    """tools.md without the lines of the restaurant tools, when they are not bound (S24b2). The text of every
    other line is unchanged."""
    from app.agents.tools import RESTAURANT_TOOLS
    return "\n".join(line for line in _part("tools.md").splitlines()
                     if not any(line.startswith(f"- {name}:") for name in RESTAURANT_TOOLS))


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
            f"means the day on the USER'S calendar ({user_tz}) — resolve it from the "
            f"user's date above, not the venue's."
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

    return "\n".join(lines)


def build_system_prompt(user_tz: str, venue_tz: str, plan_context: str = "", routing: dict | None = None) -> str:
    """The system prompt for one turn, with that turn's clocks resolved and the plan's real state.

    `routing` (live routing mode only, app/agents/routing.py) adds the outing's strategy sections and its lines
    (what, where, occasion) before the plan block, and may leave the restaurant flow out ("restaurants": False).
    Without it the prompt is unchanged."""
    routing = routing or {}
    prompt = "\n\n".join([_part("identity.md"), _time_context(user_tz, venue_tz), static_prompt(routing.get("sections"), routing.get("restaurants", True))])
    if routing.get("line"):
        prompt += "\n\n# The outing\n- " + routing["line"]
    return prompt + ("\n\n" + plan_context if plan_context else "")