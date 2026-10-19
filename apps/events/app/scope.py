"""What kind of event we keep: fun things a group of friends would do together.

Decided 2026-10-19: music, comedy and theatre, food and drink, festivals and celebrations, arts and culture,
sports. Dropped: professional events (conferences, summits, networking, trade shows), classes and workshops, civic
and religious events, kids-only programs, and anything we cannot classify (`other`). Family events are kept only
when EVENTS_SCOPE=friends_family; EVENTS_SCOPE=all keeps everything. Also Chicago only: an event whose coordinates are more than EVENTS_RADIUS_MILES (default 30) from the Loop is dropped; one
without coordinates cannot be checked and is kept. Applied to every provider at ingest, so a
model that ignores the prompt still cannot put a symposium in the table.
"""

import math
import os
import re

from app.events import Event

FRIENDS_CATEGORIES = {"music", "comedy_theatre", "food_drink", "festival_celebration", "arts_culture", "sports"}
EXCLUDE = re.compile(
    r"\b(conferences?|symposi(?:um|a)|summits?|webinars?|seminars?|workshops?|networking|trade shows?|career fairs?|job fairs?|"
    r"classes|class|courses?|tutoring|support groups?|town halls?|board meetings?|rallies|rally|worship|church services?|"
    r"toddlers?|preschool|story ?time)\b", re.I)


# The Chicago area: this far from the Loop, in miles (EVENTS_RADIUS_MILES; 0 turns the check off).
LOOP = (41.8781, -87.6298)


def radius_miles() -> float:
    return float(os.getenv("EVENTS_RADIUS_MILES", "30"))


def miles_from_loop(lat: float, lng: float) -> float:
    p1, p2 = math.radians(LOOP[0]), math.radians(lat)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng - LOOP[1]) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(a))


def scope() -> str:
    return os.getenv("EVENTS_SCOPE", "friends").lower()


def reason_to_drop(event: Event, mode: str | None = None) -> str | None:
    """Why this event is out of scope, or None to keep it."""
    mode = mode or scope()
    limit = radius_miles()
    if limit and event.lat is not None and event.lng is not None:
        miles = miles_from_loop(event.lat, event.lng)
        if miles > limit:
            return f"outside the Chicago area ({miles:.0f} mi from the Loop)"      # an event with no coordinates is kept
    if mode == "all":
        return None
    if EXCLUDE.search(f"{event.title} {event.venue_name or ''}"):
        return "professional, class or civic event"
    allowed = FRIENDS_CATEGORIES | ({"family"} if mode == "friends_family" else set())
    if event.category not in allowed:
        return f"category {event.category} is out of scope"
    return None
