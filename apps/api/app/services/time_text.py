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
