# app/services/availability_service.py
# Generic availability check for ONE or MANY users. For each user it pulls real
# busy intervals from Google Calendar when connected, and falls back to the mock
# calendar otherwise. Computes the common free windows across connected members.

from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo

from app.data.mock_users import MOCK_USERS
from app.persistence import tokens
from app.services import clock, google_calendar

# Free windows are computed and labelled on the VENUE's clock: a 9am–10pm window
# means the outing's local day, not the organizer's. The zone is a parameter (not
# the module constant it used to be) so a plan outside the pilot city gets its own.
DAY_START_HOUR = 9
DAY_END_HOUR = 22
MIN_WINDOW_MINUTES = 60
MAX_WINDOWS = 8


def _parse_rfc3339(s: str) -> datetime:
    # Google returns e.g. "2026-05-30T18:00:00Z" or with offset.
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _fmt(dt: datetime, tz: ZoneInfo) -> str:
    return dt.astimezone(tz).strftime("%-I:%M %p")


def _label(start: datetime, end: datetime, tz: ZoneInfo) -> str:
    """e.g. "Thu Oct 2 · 7:00 PM–9:00 PM CDT".

    The zone abbreviation is not decoration — an organizer reading this from a
    different time zone has to know which clock these times are on.
    """
    s = start.astimezone(tz)
    zone_label = s.strftime("%Z")
    return f"{s.strftime('%a %b %-d')} · {_fmt(start, tz)}–{_fmt(end, tz)} {zone_label}".rstrip()


def _common_free_windows(now: datetime, days_ahead: int, busy: list, tz: ZoneInfo) -> list:
    """busy: list of (start, end) aware datetimes from all connected members."""
    busy_tz = sorted((s.astimezone(tz), e.astimezone(tz)) for s, e in busy)
    windows = []

    for d in range(days_ahead):
        day = (now.astimezone(tz) + timedelta(days=d)).date()
        cand_start = datetime.combine(day, time(DAY_START_HOUR, 0), tzinfo=tz)
        cand_end = datetime.combine(day, time(DAY_END_HOUR, 0), tzinfo=tz)
        cand_start = max(cand_start, now.astimezone(tz))
        if cand_end <= cand_start:
            continue

        # Busy intervals clipped to this candidate window.
        day_busy = sorted(
            (max(s, cand_start), min(e, cand_end))
            for s, e in busy_tz
            if e > cand_start and s < cand_end
        )

        cursor = cand_start
        for bs, be in day_busy:
            if bs > cursor:
                _maybe_add(windows, cursor, bs, tz)
            cursor = max(cursor, be)
        if cursor < cand_end:
            _maybe_add(windows, cursor, cand_end, tz)

        if len(windows) >= MAX_WINDOWS:
            break

    return windows[:MAX_WINDOWS]


def _maybe_add(windows: list, start: datetime, end: datetime, tz: ZoneInfo):
    if (end - start) >= timedelta(minutes=MIN_WINDOW_MINUTES):
        windows.append({
            "start": start.astimezone(timezone.utc).isoformat(),
            "end": end.astimezone(timezone.utc).isoformat(),
            "label": _label(start, end, tz),
        })


def get_availability(user_ids, days_ahead: int = 7, venue_tz: str = None) -> dict:
    """Availability for any set of users (works for a single id or a whole group).

    `venue_tz` is the outing's IANA zone — it sets the day boundaries and how the
    window labels read. Defaults to the pilot city so existing callers are unchanged.
    """
    tz = clock.zone(clock.normalize_tz(venue_tz, clock.VENUE_TZ))
    user_ids = [u for u in (user_ids or []) if u]
    now = datetime.now(tz=timezone.utc)
    time_min, time_max = now.isoformat(), (now + timedelta(days=days_ahead)).isoformat()

    members = []
    connected, not_connected = [], []
    all_busy = []  # (start,end) across connected members

    for uid in user_ids:
        profile = MOCK_USERS.get(uid, {})
        name = profile.get("name", uid)
        tok = tokens.get_token(uid)

        if tok:
            try:
                raw = google_calendar.free_busy(tok, time_min, time_max)
                intervals = [(_parse_rfc3339(b["start"]), _parse_rfc3339(b["end"])) for b in raw]
                all_busy.extend(intervals)
                connected.append(name)
                members.append({
                    "user_id": uid, "name": name, "connected": True, "provider": "google",
                    "email": tok.get("email"),
                    "busy_intervals": [
                        {"start": s.isoformat(), "end": e.isoformat()} for s, e in intervals
                    ],
                })
                continue
            except Exception as e:
                # Token bad/expired — treat as not connected, surface the reason.
                not_connected.append(name)
                members.append({
                    "user_id": uid, "name": name, "connected": False, "provider": None,
                    "error": str(e),
                    "mock_busy_slots": profile.get("calendar", {}).get("mock_busy_slots", []),
                })
                continue

        not_connected.append(name)
        members.append({
            "user_id": uid, "name": name, "connected": False, "provider": None,
            "mock_busy_slots": profile.get("calendar", {}).get("mock_busy_slots", []),
        })

    common = _common_free_windows(now, days_ahead, all_busy, tz) if connected else []

    if connected and common:
        note = f"Found common free times for {len(connected)} connected calendar(s)."
    elif connected:
        note = "Connected calendars are fully booked in the window — try a wider range."
    else:
        note = "No calendars connected — connect Google Calendar for real free/busy."

    return {
        "members": members,
        "connected": connected,
        "not_connected": not_connected,
        "common_free_windows": common,
        "note": note,
    }
