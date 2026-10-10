# app/services/reservation_service.py
# Best-effort reservation availability for the top picks.
#
# NOTE: OpenTable has no public availability API, so we do NOT scrape it live here.
# Instead we annotate each venue with:
#   - a reservation `status` derived from Google Places' `reservable` signal, and
#   - a ready-to-click OpenTable search deep link for the exact date / time / party,
#     so the user can confirm the live table in one tap.
# The check_* function is the single seam to swap in a real provider (an OpenTable
# partner API or Google Reserve) later — the node and the frontend stay unchanged.

import re
from urllib.parse import urlencode

# Rough clock time for a named part of the day, so we can build a concrete
# OpenTable dateTime even when the user only said "dinner" / "evening".
_PART_OF_DAY = {
    "breakfast": "09:00",
    "morning": "09:30",
    "brunch": "11:00",
    "lunch": "12:30",
    "noon": "12:00",
    "afternoon": "15:00",
    "evening": "19:00",
    "dinner": "19:00",
    "tonight": "19:00",
    "night": "21:00",
    "late": "22:00",
}


def _to_clock(time_of_day):
    """Normalize a time_of_day into HH:MM (24h), or None if we can't tell.

    Handles '19:00', '7pm', '7:30 pm', and named parts of day ('evening')."""
    if not time_of_day:
        return None
    s = str(time_of_day).strip().lower()

    # Named part of day.
    for key, clock in _PART_OF_DAY.items():
        if re.search(rf"\b{key}\b", s):      # whole words: "afternoon" must not match "noon"
            return clock

    # 12h clock like "7pm" or "7:30 pm".
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", s)
    if m:
        hour = int(m.group(1)) % 12
        if m.group(3) == "pm":
            hour += 12
        return f"{hour:02d}:{int(m.group(2) or 0):02d}"

    # 24h clock like "19:00" or "19".
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", s)
    if m:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    m = re.fullmatch(r"(\d{1,2})", s)
    if m and 0 <= int(m.group(1)) <= 23:
        return f"{int(m.group(1)):02d}:00"
    return None


def _opentable_search_url(name, city, party_size, date, clock):
    """A search link that lands the user on OpenTable's availability view."""
    term = name if not city else f"{name} {city}"
    params = {"term": term}
    if party_size:
        params["covers"] = int(party_size)
    if date and clock:
        params["dateTime"] = f"{date}T{clock}"
    return "https://www.opentable.com/s?" + urlencode(params)


def check_reservations(places, date=None, time_of_day=None, party_size=None, city=None):
    """Annotate each place with a `reservation` block. Non-destructive: returns new
    dicts, leaving the originals untouched.

    status:
      - "reservable"      Places reports it takes reservations — check the link for a table
      - "walk_in_only"    Places reports it does not take reservations
      - "unknown"         no signal — the link still lets the user check
    """
    clock = _to_clock(time_of_day)
    annotated = []
    for p in places:
        reservable = p.get("reservable")
        if reservable is True:
            status = "reservable"
        elif reservable is False:
            status = "walk_in_only"
        else:
            status = "unknown"

        when = date or "your date"
        if clock:
            when = f"{when} at {clock}"
        note = {
            "reservable": f"Takes reservations — check availability for {when}.",
            "walk_in_only": "Walk-in only — no online reservations.",
            "unknown": f"Reservation status unknown — check availability for {when}.",
        }[status]

        out = dict(p)
        out["reservation"] = {
            "status": status,
            "for_date": date,
            "for_time": clock or time_of_day,
            "party_size": party_size,
            "opentable_search_url": _opentable_search_url(
                p.get("name", ""), city, party_size, date, clock
            ),
            "note": note,
            # This is a best-effort annotation, not a confirmed live check.
            "live_checked": False,
        }
        annotated.append(out)
    return annotated
