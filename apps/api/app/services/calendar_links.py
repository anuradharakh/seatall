"""Add-to-calendar for a booked plan: a pre-filled Google Calendar link and an .ics file (Apple, Outlook).

Needs no calendar connection and no Google permission: the person opens the link and saves the event themselves.
Pure functions over the plan view (`plans.plan_view`), so the link and the file always say the same thing."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

DEFAULT_LENGTH = timedelta(hours=2)   # when the venue gave no end time


def event(view: dict) -> dict | None:
    """The event for the plan's active booking, or None (no booking, or the plan is over or cancelled)."""
    if view.get("is_past") or view.get("status") == "cancelled":
        return None
    booking = next((b for b in view.get("bookings") or [] if b["status"] in ("held", "confirmed")), None)
    if not booking or not booking.get("start_at"):
        return None
    option = next((o for o in view.get("options") or [] if o["id"] == booking["option_id"]), {})
    venue = option.get("name") or "the restaurant"
    start = datetime.fromisoformat(booking["start_at"])
    end = datetime.fromisoformat(booking["end_at"]) if booking.get("end_at") else start + DEFAULT_LENGTH
    title = view.get("title")
    details = f"Booked with SeatAll for {booking['party_size']}."
    if booking.get("confirmation_number"):
        details += f" Confirmation code {booking['confirmation_number']}."
    return {
        "uid": f"{booking['id']}@seatall",
        "title": f"{title} at {venue}" if title else venue,
        "start": start, "end": end,
        "location": ", ".join(p for p in (option.get("name"), option.get("area")) if p),
        "details": details,
    }


def _utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def google_url(ev: dict) -> str:
    query = urlencode({
        "action": "TEMPLATE", "text": ev["title"], "dates": f"{_utc(ev['start'])}/{_utc(ev['end'])}",
        "details": ev["details"], "location": ev["location"],
    })
    return f"https://calendar.google.com/calendar/render?{query}"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(ev: dict) -> str:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SeatAll//Plans//EN", "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{ev['uid']}",
        f"DTSTAMP:{_utc(datetime.now(timezone.utc))}",
        f"DTSTART:{_utc(ev['start'])}", f"DTEND:{_utc(ev['end'])}",
        f"SUMMARY:{_escape(ev['title'])}",
        f"LOCATION:{_escape(ev['location'])}",
        f"DESCRIPTION:{_escape(ev['details'])}",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
