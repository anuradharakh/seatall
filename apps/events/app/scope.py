"""What kind of event we keep: fun things a group of friends would do together.

Decided 2026-10-19: music, comedy and theatre, food and drink, festivals and celebrations, arts and culture,
sports, get-togethers (`social`, added 2026-10-28). Dropped: professional events (conferences, summits, networking, trade shows;
since 2026-11-02 also founder, investor, alumni, panel, AI and industry meetups), classes and workshops, civic (and volunteering)
and religious events, kids-only programs, and anything we cannot classify (`other`). Family events are kept only
when EVENTS_SCOPE=friends_family; EVENTS_SCOPE=all keeps everything. Also Chicago only: an event whose coordinates are more than EVENTS_RADIUS_MILES (default 30) from the Loop is dropped; one
without coordinates cannot be checked and is kept. Applied to every provider at ingest, so a
model that ignores the prompt still cannot put a symposium in the table.
"""

import math
import os
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.events import Event

FRIENDS_CATEGORIES = {"music", "comedy_theatre", "food_drink", "festival_celebration", "arts_culture", "sports", "social"}
EXCLUDE = re.compile(
    r"\b(conferences?|symposi(?:um|a)|summits?|webinars?|seminars?|workshops?|networking|trade shows?|career fairs?|job fairs?|"
    r"classes|class|courses?|tutoring|support groups?|town halls?|board meetings?|rallies|rally|worship|church services?|bible study|"
    r"toddlers?|preschool|story ?time|volunteer(?:s|ing)?|"
    # work events (added 2026-11-02 for Luma, where most results are meetups for a profession)
    r"founders?(?! brewing)|investors?|venture|vcs?|operators?|executives?|ciso|cfos?|ceos?|leaders(?:hip)?|alumni|panel|roundtable|"
    r"fireside chat|b2b|saas|fintech|startups?|entrepreneurs?|business owners?|small business|pitch (?:events?|night|day|competition)|"
    r"demo day|hackathon|buildathon|user group|co-?working|co-?work|chamber of commerce|customer appreciation|recruiting|"
    r"oncology|radiology|wealth|tax)\b", re.I)
AI = re.compile(r"\bAI\b")                       # case-sensitive: "AI Builders" goes, Ai Weiwei stays


def is_work(text: str) -> bool:
    """True when the words say professional, class or civic event (titles, venues; Luma also checks hosts and calendar)."""
    return bool(EXCLUDE.search(text) or AI.search(text))


# The Chicago area: this far from the Loop, in miles (EVENTS_RADIUS_MILES; 0 turns the check off).
LOOP = (41.8781, -87.6298)


def radius_miles() -> float:
    return float(os.getenv("EVENTS_RADIUS_MILES", "30"))


def miles_from_loop(lat: float, lng: float) -> float:
    p1, p2 = math.radians(LOOP[0]), math.radians(lat)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng - LOOP[1]) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(a))


CHICAGO = ZoneInfo("America/Chicago")


def earliest_day(now: datetime | None = None, today: date | None = None) -> date:
    """The first day we keep events for: tomorrow in Chicago (EVENTS_MIN_DAYS_AHEAD, default 1; 0 would keep today).
    `today` fixes the date (tests); otherwise it is the current date in Chicago."""
    today = today or (now or datetime.now(timezone.utc)).astimezone(CHICAGO).date()
    return today + timedelta(days=int(os.getenv("EVENTS_MIN_DAYS_AHEAD", "1")))


def too_soon(event: Event, earliest: date) -> bool:
    """True when the event is over before `earliest` (today or earlier). A multi-day event still running is kept."""
    return (event.end_at or event.start_at).astimezone(CHICAGO).date() < earliest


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
    if is_work(f"{event.title} {event.venue_name or ''}"):
        return "professional, class or civic event"
    allowed = FRIENDS_CATEGORIES | ({"family"} if mode == "friends_family" else set())
    if event.category not in allowed:
        return f"category {event.category} is out of scope"
    return None
