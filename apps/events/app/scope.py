"""What kind of event we keep: fun things a group of friends would do together.

Decided 2026-10-19: music, comedy and theatre, food and drink, festivals and celebrations, arts and culture,
sports. Dropped: professional events (conferences, summits, networking, trade shows), classes and workshops, civic
and religious events, kids-only programs, and anything we cannot classify (`other`). Family events are kept only
when EVENTS_SCOPE=friends_family; EVENTS_SCOPE=all keeps everything. Applied to every provider at ingest, so a
model that ignores the prompt still cannot put a symposium in the table.
"""

import os
import re

from app.events import Event

FRIENDS_CATEGORIES = {"music", "comedy_theatre", "food_drink", "festival_celebration", "arts_culture", "sports"}
EXCLUDE = re.compile(
    r"\b(conferences?|symposi(?:um|a)|summits?|webinars?|seminars?|workshops?|networking|trade shows?|career fairs?|job fairs?|"
    r"classes|class|courses?|tutoring|support groups?|town halls?|board meetings?|rallies|rally|worship|church services?|"
    r"toddlers?|preschool|story ?time)\b", re.I)


def scope() -> str:
    return os.getenv("EVENTS_SCOPE", "friends").lower()


def reason_to_drop(event: Event, mode: str | None = None) -> str | None:
    """Why this event is out of scope, or None to keep it."""
    mode = mode or scope()
    if mode == "all":
        return None
    if EXCLUDE.search(f"{event.title} {event.venue_name or ''}"):
        return "professional, class or civic event"
    allowed = FRIENDS_CATEGORIES | ({"family"} if mode == "friends_family" else set())
    if event.category not in allowed:
        return f"category {event.category} is out of scope"
    return None
