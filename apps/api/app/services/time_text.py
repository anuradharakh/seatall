"""Turning what people say about time into a clock time: "7pm", "19:00", "lunch", "afternoon"."""

import re

# Rough clock time for a named part of the day, for when someone only says "lunch" or "evening".
PART_OF_DAY = {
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


def to_clock(time_of_day):
    """Normalize a time_of_day into HH:MM (24h), or None if we can't tell.

    Handles '19:00', '7pm', '7:30 pm', and named parts of day ('evening')."""
    if not time_of_day:
        return None
    s = str(time_of_day).strip().lower()

    # Named part of day.
    for key, clock in PART_OF_DAY.items():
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


# ── Days: what people say about the day ("tomorrow", "Friday", "next Friday", "the 24th") → a date ────────────────
# The model used to do this arithmetic itself, and "next Friday" came out Oct 23 in one run and Oct 30 in another.
# Code does it now; the only judgment is "next <weekday>" while that weekday is still ahead THIS week (said on Monday,
# "next Friday" is this Friday or the one after): that is ambiguous, and SeatAll asks once (decided 2026-10-19).

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WD = {**{d: i for i, d in enumerate(WEEKDAYS)}, **{d[:3]: i for i, d in enumerate(WEEKDAYS)},
       "tues": 1, "weds": 2, "thur": 3, "thurs": 3, "weekend": 5}
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")
_MON = {**{m: i + 1 for i, m in enumerate(MONTHS)}, **{m[:3]: i + 1 for i, m in enumerate(MONTHS)}, "sept": 9}
_WD_WORDS = "|".join(sorted(_WD, key=len, reverse=True))
_MON_WORDS = "|".join(sorted(_MON, key=len, reverse=True))
_MON_DAY_FIRST = "|".join(sorted((m for m in _MON if m != "may"), key=len, reverse=True))   # "7 may work" isn't May 7


def _next_weekday(today, wd: int, include_today: bool = True):
    from datetime import timedelta
    ahead = (wd - today.weekday()) % 7
    if ahead == 0 and not include_today:
        ahead = 7
    return today + timedelta(days=ahead)


def _month_day(today, month: int | None, day: int):
    """The next such date from today: "the 24th" this month or next, "Oct 24" this year or next. None if impossible."""
    from datetime import date
    candidates = []
    if month:
        for year in (today.year, today.year + 1):
            try:
                candidates.append(date(year, month, day))
            except ValueError:
                pass
    else:
        for k in range(0, 13):
            y, m = today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1
            try:
                candidates.append(date(y, m, day))
            except ValueError:
                pass
    return next((c for c in candidates if c >= today), None)


def _resolve(text, today, now=None):
    """resolve_day, plus the words that named the day (for explain_day). `now`: the person's local "HH:MM"; a weekday
    that is today, with a time named that has already passed, is next week's ("Saturday afternoon", said on Saturday
    night)."""
    from datetime import date, timedelta
    s = re.sub(r"\s+", " ", str(text or "").strip().lower())
    none = ("none", None, None, None)
    if not s:
        return none
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s)
    if m:
        try:
            return "date", date(int(m.group(1)), int(m.group(2)), int(m.group(3))), None, m.group(0)
        except ValueError:
            return none
    for pattern, ahead in ((r"\bday after tomorrow\b", 2), (r"\b(tomorrow|tmrw|tmr)\b", 1),
                           (r"\b(today|tonight|this evening)\b", 0)):
        m = re.search(pattern, s)
        if m:
            return "date", today + timedelta(days=ahead), None, m.group(0)
    m = re.search(rf"\b({_MON_WORDS})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b", s) or \
        re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({_MON_DAY_FIRST})\b", s)
    if m:
        a, b = m.group(1), m.group(2)
        month, day = (_MON[a], int(b)) if a in _MON else (_MON[b], int(a))
        d = _month_day(today, month, day)
        return ("date", d, None, m.group(0)) if d else none
    m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", s)                       # US: 10/24
    if m:
        d = _month_day(today, int(m.group(1)), int(m.group(2))) if 1 <= int(m.group(1)) <= 12 else None
        return ("date", d, None, m.group(0)) if d else none
    # an explicit day of the month wins over a weekday: "next Friday, the 30th" is the 30th
    m = re.search(r"\bthe (\d{1,2})(?:st|nd|rd|th)\b", s) or re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", s)
    if m:
        d = _month_day(today, None, int(m.group(1)))
        return ("date", d, None, m.group(0)) if d else none
    m = re.search(rf"\b(next|this|coming|on)? ?({_WD_WORDS})s?\b", s)
    if m:
        wd, phrase = _WD[m.group(2)], m.group(0).strip()
        if m.group(1) == "next":
            coming = _next_weekday(today, wd, include_today=False)
            if (coming - today).days <= 6 - today.weekday():            # still ahead this week (Mon–Sun): ambiguous
                return "ambiguous", None, (coming, coming + timedelta(days=7)), phrase
            return "date", coming, None, phrase
        day = _next_weekday(today, wd)
        said_time = to_clock(s)
        if day == today and now and said_time and said_time <= now:
            day += timedelta(days=7)
        return "date", day, None, phrase
    return none


def resolve_day(text, today, now=None):
    """The day `text` names, seen from `today` (the person's own calendar day). Returns
      ("date", d, None)            one day
      ("ambiguous", None, (a, b))  "next Friday" said while this Friday is still ahead: a = this Friday, b = the next
      ("none", None, None)         not a day we can tell ("next week", "soon", nothing)
    A YYYY-MM-DD passes through. Days only: the time of day is to_clock's."""
    return _resolve(text, today, now)[:3]


def _label(d) -> str:
    return f"{d:%a %b} {d.day}"


def explain_day(text, today, now=None) -> str | None:
    """A line for the prompt about the day words in the person's message, worked out in code, so the model never does
    the calendar arithmetic (it said "next Friday, October 23rd" in one run and "October 30" in another without
    calling a tool). None when the message names no day."""
    kind, day, options, phrase = _resolve(text, today, now)
    if kind == "date" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", phrase or ""):
        return f'"{phrase}" in this message is {_label(day)}.'
    if kind == "ambiguous":
        return (f'"{phrase}" in this message could be {_label(options[0])} or {_label(options[1])}: ask which, once, '
                "before you use either day.")
    return None
