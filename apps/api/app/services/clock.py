# app/services/clock.py
# The app's single answer to "what time is it, and for whom".
#
# SeatAll deals with two clocks at once and they are NOT interchangeable:
#
#   VENUE clock  — where the outing happens. A user who says "7pm" means 7pm at
#                  the restaurant; they'll be sitting in it. Clock times, opening
#                  hours and the day boundaries for free/busy all live here.
#   USER clock   — where the person's phone is right now. Relative day words
#                  ("today", "tomorrow", "next Thursday") and "is this date in
#                  the past?" live here. Someone planning a Chicago dinner from
#                  Florida has a different calendar date than the venue does.
#
# Everything is stored/compared in UTC; these helpers only decide how a moment is
# *read* and *displayed*. Nothing in here calls datetime.now() without a zone —
# the server's own clock is never the right answer, since it depends on where the
# process happens to be deployed.

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# The pilot books in Chicago only. When other cities land, this becomes a lookup
# on the plan's city (Google Places exposes utcOffsetMinutes, but an offset can't
# do DST arithmetic for a future date — keep resolving to IANA names like this).
VENUE_TZ = "America/Chicago"


@lru_cache(maxsize=64)
def zone(tz_name: str) -> ZoneInfo:
    """ZoneInfo for an already-validated IANA name."""
    return ZoneInfo(tz_name)


def normalize_tz(tz_name, fallback: str = VENUE_TZ) -> str:
    """Return a usable IANA timezone name, falling back when it isn't one.

    `tz_name` arrives from the client, so it is untrusted: anything unknown,
    empty, or path-like is discarded rather than raising mid-conversation.
    """
    if not tz_name or not isinstance(tz_name, str):
        return fallback
    candidate = tz_name.strip()
    # ZoneInfo keys are relative names like "America/Chicago" — reject anything
    # that looks like a filesystem path before it reaches the tzdata lookup.
    if not candidate or candidate.startswith("/") or ".." in candidate:
        return fallback
    try:
        zone(candidate)
        return candidate
    except (ZoneInfoNotFoundError, ValueError):
        return fallback


def now_in(tz_name: str) -> datetime:
    """The current moment, read on `tz_name`'s clock. Real time, except inside `frozen()` (tests), so a test's
    "today" is the same for the prompt and for the day words a tool works out."""
    tz = zone(normalize_tz(tz_name))
    return _frozen.astimezone(tz) if _frozen is not None else datetime.now(tz=tz)


def today_in(tz_name: str) -> date:
    """Today's calendar date on `tz_name`'s clock."""
    return now_in(tz_name).date()


def describe_day(tz_name: str) -> str:
    """Human/LLM-readable current day, e.g. "Monday, 2026-09-28"."""
    return now_in(tz_name).strftime("%A, %Y-%m-%d")


def day_text(d: date) -> str:
    """"Sat Nov 7": the day without a leading zero. strftime's %-d is glibc/BSD only (Windows rejects it)."""
    return f"{d:%a %b} {d.day}"


def clock_text(t: datetime) -> str:
    """"7:00 PM": the hour without a leading zero (portable, unlike %-I)."""
    return f"{t.hour % 12 or 12}:{t:%M %p}"


def abbrev(tz_name: str, at: datetime | None = None) -> str:
    """Short zone name for display, e.g. "CDT". DST-correct, so it needs the
    moment being displayed — not just the zone."""
    tz = zone(normalize_tz(tz_name))
    moment = at.astimezone(tz) if at else datetime.now(tz=tz)
    return moment.strftime("%Z")


def same_calendar_day(tz_a: str, tz_b: str) -> bool:
    """Whether two zones currently agree on what day it is.

    When they disagree, a bare "tomorrow" is genuinely ambiguous and the agent
    should confirm an explicit date instead of guessing.
    """
    return today_in(tz_a) == today_in(tz_b)


# ── Overridable "now" for background jobs ─────────────────────────────────────
# Time-based rules (event-driven nudges: "pending for 24 hours", "starts tomorrow") read utc_now(), so
# tests and demos can fast-forward without waiting. Request handling keeps using the real clock above.
_offset = timedelta(0)
_frozen: datetime | None = None


def utc_now() -> datetime:
    """The current moment in UTC, after any `advance()` or inside `frozen()`."""
    return _frozen if _frozen is not None else datetime.now(timezone.utc) + _offset


def advance(by: timedelta) -> None:
    """Move utc_now() forward by `by` for the rest of the process (a demo's "skip ahead a day")."""
    global _offset
    _offset += by


@contextmanager
def frozen(at: datetime):
    """utc_now() returns `at` inside the block (tests)."""
    global _frozen
    before, _frozen = _frozen, at
    try:
        yield
    finally:
        _frozen = before
