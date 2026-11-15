"""When can this plan's people meet? (ROLLOUT S15c, TEST_001 T06)

Each person is covered by the best source we have, in this order:
    1. their calendar (free/busy; details are never kept or shown),
    2. free times they entered for this plan (members without a calendar, and guests),
    3. the usual times on their profile (each day x morning/afternoon/evening, e.g. "wednesday_evening"),
    4. nothing: they have no say yet.
Free times are intersected across everyone covered. If someone is not covered, or there is no
overlap, the answer also carries 2-3 concrete proposed times for the group to pick from.
Only group-level results leave this module — never one person's calendar or slots.

Usual times are a preference, not availability: a day outside them is not "busy" (the agent said "nobody's free
Saturday" for a group that usually goes out on weekdays). So the answer says what the windows are `based_on`, and
`check_with` names who to ask (no calendar or entered times, and the plan's time, or any common time, isn't known to
work for them), names only, never why one person in particular.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.db.models.people import WEEKDAYS
from app.services import clock

DAY_START, DAY_END = 9, 22
MIN_WINDOW = timedelta(minutes=60)
MAX_WINDOWS, MAX_PROPOSALS = 8, 3
DAYS_AHEAD = 7
MAX_DAYS_AHEAD = 90           # how far a day asked about (or the plan's own day) may be checked
PART_OF_DAY = {"morning": (9, 12), "afternoon": (12, 17), "evening": (17, 22)}
PROPOSAL_START, PROPOSAL_LENGTH = time(19, 0), timedelta(hours=2)
WEEKEND = (4, 5, 6)           # Fri, Sat, Sun evenings are the natural first proposals


def _bounds(now: datetime, tz: ZoneInfo, days: int) -> list[tuple[datetime, datetime]]:
    """Each day's 9:00-22:00 on the outing's clock, starting no earlier than `now`."""
    out = []
    for d in range(days):
        day = (now.astimezone(tz) + timedelta(days=d)).date()
        start = max(datetime.combine(day, time(DAY_START), tzinfo=tz), now.astimezone(tz))
        end = datetime.combine(day, time(DAY_END), tzinfo=tz)
        if end > start:
            out.append((start, end))
    return out


def _day_bounds(day: date, now: datetime, tz: ZoneInfo) -> list[tuple[datetime, datetime]]:
    """One day's 9:00-22:00, or nothing when it is past or too far ahead."""
    today = now.astimezone(tz).date()
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        return []
    return _bounds(now, tz, (day - today).days + 1)[-1:] if day != today else _bounds(now, tz, 1)


def bounds_for(now: datetime, tz: ZoneInfo, days: int = DAYS_AHEAD, day: date | None = None,
               at: datetime | None = None) -> list[tuple[datetime, datetime]]:
    """The days checked: the day asked about alone; else the next `days`, plus the plan's own day when it is further
    ahead (only the next 7 days were checked, so a plan three weeks out could never be checked)."""
    if day is not None:
        return _day_bounds(day, now, tz)
    out = _bounds(now, tz, days)
    if at is not None and (not out or at.astimezone(tz).date() > out[-1][0].date()):
        out += _day_bounds(at.astimezone(tz).date(), now, tz)
    return out


def _clip(intervals, bounds):
    """The parts of `intervals` that fall inside the day bounds."""
    out = []
    for bs, be in bounds:
        for s, e in intervals:
            lo, hi = max(s, bs), min(e, be)
            if hi > lo:
                out.append((lo, hi))
    return sorted(out)


def _subtract(bounds, busy):
    """Day bounds minus busy intervals."""
    free = []
    for bs, be in bounds:
        cursor = bs
        for s, e in sorted(x for x in busy if x[1] > bs and x[0] < be):
            if s > cursor:
                free.append((cursor, min(s, be)))
            cursor = max(cursor, e)
        if cursor < be:
            free.append((cursor, be))
    return free


def _from_preferred(prefs: list[str], bounds, tz: ZoneInfo):
    """Usual times ("wednesday_evening") as windows in the days ahead."""
    out = []
    for bs, be in bounds:
        day = WEEKDAYS[bs.astimezone(tz).weekday()]
        for pref in prefs:
            d, _, part = pref.partition("_")
            if d != day or part not in PART_OF_DAY:
                continue
            h0, h1 = PART_OF_DAY[part]
            lo = max(bs, datetime.combine(bs.date(), time(h0), tzinfo=tz))
            hi = min(be, datetime.combine(bs.date(), time(h1), tzinfo=tz))
            if hi > lo:
                out.append((lo, hi))
    return sorted(out)


def _intersect(a, b):
    out = []
    for s1, e1 in a:
        for s2, e2 in b:
            lo, hi = max(s1, s2), min(e1, e2)
            if hi > lo:
                out.append((lo, hi))
    return sorted(out)


def _label(start: datetime, end: datetime, tz: ZoneInfo) -> str:
    s, e = start.astimezone(tz), end.astimezone(tz)
    return f"{clock.day_text(s)} · {clock.clock_text(s)}–{clock.clock_text(e)} {s:%Z}".rstrip()


def _window(start, end, tz) -> dict:
    return {"start": start.astimezone(timezone.utc).isoformat(), "end": end.astimezone(timezone.utc).isoformat(), "label": _label(start, end, tz)}


def compute(people: list[dict], tz_name: str, now: datetime | None = None, days: int = DAYS_AHEAD,
            at: datetime | None = None, day: date | None = None) -> dict:
    """people: [{name, busy: [(s,e)]|None (calendar), slots: [(s,e)]|None, preferred: [str]|None}]. `at`: the plan's
    start, when it has one (who to check with is about that time). `day`: only that day (the day asked about)."""
    tz = ZoneInfo(tz_name)
    now = now or datetime.now(timezone.utc)
    bounds = bounds_for(now, tz, days, day, at)
    sources = {"calendar": [], "slots": [], "preferred_times": [], "none": []}
    free_per_person, usual_by_name = [], {}
    for p in people:
        if p.get("busy") is not None:
            sources["calendar"].append(p["name"])
            free_per_person.append(_subtract(bounds, p["busy"]))
        elif p.get("slots"):
            sources["slots"].append(p["name"])
            free_per_person.append(_clip(p["slots"], bounds))
        elif p.get("preferred"):
            sources["preferred_times"].append(p["name"])
            usual = _from_preferred(p["preferred"], bounds, tz)
            free_per_person.append(usual)
            usual_by_name[p["name"]] = usual
        else:
            sources["none"].append(p["name"])

    common = None
    for free in free_per_person:
        common = free if common is None else _intersect(common, free)
    windows = [_window(s, e, tz) for s, e in (common or []) if e - s >= MIN_WINDOW][:MAX_WINDOWS]

    proposals = []
    if sources["none"] or not windows:
        # Candidate evenings, best first: most known people free, then Fri/Sat/Sun, then soonest.
        scored = []
        for bs, _ in bounds:
            start = datetime.combine(bs.astimezone(tz).date(), PROPOSAL_START, tzinfo=tz)
            if start <= now:
                continue
            fits = [any(s <= start and start + PROPOSAL_LENGTH <= e for s, e in free) for free in free_per_person]
            free_count = sum(fits)
            usual_fits = sum(1 for name, usual in usual_by_name.items()
                             if any(s <= start and start + PROPOSAL_LENGTH <= e for s, e in usual))
            scored.append((-free_count, start.weekday() not in WEEKEND, start, free_count, usual_fits))
        known = len(free_per_person) - len(usual_by_name)
        for _, _, start, free_count, usual_fits in sorted(scored)[:MAX_PROPOSALS]:
            # free (a calendar or entered times) and fits_usual_times (usual times only) are counted apart: usual
            # times say nothing about being free, and one count called both "free"
            proposals.append({**_window(start, start + PROPOSAL_LENGTH, tz), "free": free_count - usual_fits, "of": known,
                              "fits_usual_times": usual_fits, "of_usual": len(usual_by_name)})
        proposals.sort(key=lambda w: w["start"])

    # What the windows rest on, in words that don't overclaim: a calendar or entered times show who is free; usual
    # times only show what people usually prefer ("free" was said for both, and the agent called people free)
    hard = " and ".join(w for w, on in (("calendars", sources["calendar"]), ("entered times", sources["slots"])) if on)
    usual = bool(sources["preferred_times"])
    based_on = (f"{hard} and usual times" if hard and usual else hard if hard else
                "usual times only" if usual else "nothing yet")
    if windows and hard and not usual and not sources["none"]:
        note = f"Times everyone is free, from their {hard}."
    elif windows and hard:
        note = (f"Common times: free by {hard} for some, within usual times for the rest"
                + (", and unknown for others." if sources["none"] else "."))
    elif windows:
        note = ("No calendar or entered times: these times fit everyone's usual times, which says nothing about "
                "whether anyone is free.")
    else:
        note = "No common time is known yet: offer the proposed times and let the group pick."
    # Who to ask: no calendar or entered times, and the plan's time (or, with no time, any common time) isn't known
    # to work for them. Usual times only count as a fit, never as busy.
    check_with = list(sources["none"])
    for name, usual in usual_by_name.items():
        if at is not None:
            fits = any(s <= at and at + PROPOSAL_LENGTH <= e for s, e in usual)
        else:
            fits = bool(windows)
        if not fits:
            check_with.append(name)
    return {"windows": windows, "sources": sources, "proposals": proposals, "note": note, "based_on": based_on,
            "check_with": check_with}


# The start times a time picker offers each day (brunch, lunch, evening), each checked for PROPOSAL_LENGTH.
SLOT_TIMES = (time(10, 0), time(12, 0), time(13, 0), time(18, 0), time(19, 0), time(20, 0))


def counts(people: list[dict], tz_name: str, now: datetime | None = None, days: int = 14,
           slot_times=SLOT_TIMES) -> dict:
    """For each day ahead and each start time in `slot_times`: how many people are free for PROPOSAL_LENGTH, as
    counts only. Same sources as compute(): a calendar or entered times say who is free (`free` of `of`); usual times
    only say what fits someone's usual times (`fits_usual_times` of `of_usual`); `unknown` people have neither."""
    tz = ZoneInfo(tz_name)
    now = now or datetime.now(timezone.utc)
    bounds = _bounds(now, tz, days)
    known, usual, unknown = [], [], 0
    for p in people:
        if p.get("busy") is not None:
            known.append(_subtract(bounds, p["busy"]))
        elif p.get("slots"):
            known.append(_clip(p["slots"], bounds))
        elif p.get("preferred"):
            usual.append(_from_preferred(p["preferred"], bounds, tz))
        else:
            unknown += 1
    times = []
    for bs, _ in bounds:
        for t in slot_times:
            start = datetime.combine(bs.astimezone(tz).date(), t, tzinfo=tz)
            end = start + PROPOSAL_LENGTH
            if start <= now:
                continue
            fits = lambda free: any(s <= start and end <= e for s, e in free)
            times.append({**_window(start, end, tz), "free": sum(map(fits, known)), "of": len(known),
                          "fits_usual_times": sum(map(fits, usual)), "of_usual": len(usual)})
    return {"times": times, "people": len(people), "unknown": unknown}


EVENT_LENGTH = timedelta(hours=2)        # an event with no end is assumed to take this long
RUN_DAYS = 14                            # a run of days (an exhibit) is checked on each of the next two weeks' days


def fit(people: list[dict], tz_name: str, start: datetime, end: datetime | None, now: datetime | None = None,
        all_day: bool = False) -> dict:
    """How well the group's time fits one event, as counts only (never who): `free` of `of` have a calendar or entered
    times that show them free for the whole event; `fits_usual_times` of `of_usual` only have usual times (a preference,
    not "free"); `unknown` have neither. A run of several days (an exhibit) asks whether people are free at a usual
    start time on any day of the run in the next two weeks, and keeps the best day. `score` is 0-100 over the people
    we know something about (usual times count half), or None when we know nothing."""
    tz = ZoneInfo(tz_name)
    now = now or datetime.now(timezone.utc)
    end = end or start + EVENT_LENGTH
    if all_day and end - start <= timedelta(days=1):         # "time not listed": any usual start time that day will do
        return _best_day_of_run(people, tz_name, start, start + timedelta(days=1), now)
    if end - start > timedelta(days=1):
        return _best_day_of_run(people, tz_name, start, end, now)
    if end <= now:
        return {"free": 0, "of": 0, "fits_usual_times": 0, "of_usual": 0, "unknown": len(people), "score": None}
    bounds = [(min(start, now), max(end, now))]
    known, usual, unknown = [], [], 0
    for p in people:
        if p.get("busy") is not None:
            known.append(_subtract(bounds, p["busy"]))
        elif p.get("slots"):
            known.append(_clip(p["slots"], bounds))
        elif p.get("preferred"):
            usual.append(_from_preferred(p["preferred"], [(start.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0),
                                                           start.astimezone(tz).replace(hour=23, minute=59))], tz))
        else:
            unknown += 1
    covers = lambda free: any(s <= start and end <= e for s, e in free)
    return _scored(sum(map(covers, known)), len(known), sum(map(covers, usual)), len(usual), unknown)


def _scored(free: int, of: int, usual_fit: int, of_usual: int, unknown: int) -> dict:
    known = of + of_usual
    score = round(100 * (free + 0.5 * usual_fit) / known) if known else None
    return {"free": free, "of": of, "fits_usual_times": usual_fit, "of_usual": of_usual, "unknown": unknown, "score": score}


def _best_day_of_run(people: list[dict], tz_name: str, start: datetime, end: datetime, now: datetime) -> dict:
    first, last = max(start, now), min(end, now + timedelta(days=RUN_DAYS))
    if last <= first:
        return {"free": 0, "of": 0, "fits_usual_times": 0, "of_usual": 0, "unknown": len(people), "score": None}
    days = max(1, min(RUN_DAYS, (last.date() - first.date()).days + 1))
    best = None
    for slot in counts(people, tz_name, now, days=days)["times"]:
        if not (first <= datetime.fromisoformat(slot["start"]) <= last):
            continue
        known = slot["of"] + slot["of_usual"]
        result = _scored(slot["free"], slot["of"], slot["fits_usual_times"], slot["of_usual"], len(people) - known)
        if best is None or (result["score"] or -1) > (best["score"] or -1):
            best = result
    return best or {"free": 0, "of": 0, "fits_usual_times": 0, "of_usual": 0, "unknown": len(people), "score": None}
