"""Add-to-calendar: the Google link and the .ics file for a booked plan."""

from app.services import calendar_links

VIEW = {
    "status": "booked", "is_past": False, "title": "Wine Thursday",
    "options": [{"id": "o1", "name": "Beta Grill", "area": "West Loop"}],
    "bookings": [{"id": "b1", "option_id": "o1", "status": "confirmed", "start_at": "2026-11-05T20:00:00-06:00",
                  "end_at": None, "party_size": 3, "confirmation_number": "SA-1234"}],
}


def test_the_event_comes_from_the_active_booking():
    ev = calendar_links.event(VIEW)
    assert ev["title"] == "Wine Thursday at Beta Grill" and ev["location"] == "Beta Grill, West Loop"
    assert "SA-1234" in ev["details"] and "for 3" in ev["details"]
    assert (ev["end"] - ev["start"]).total_seconds() == 2 * 3600          # no end from the venue: two hours


def test_the_google_link_is_in_utc():
    url = calendar_links.google_url(calendar_links.event(VIEW))
    assert url.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE")
    assert "dates=20261106T020000Z%2F20261106T040000Z" in url             # 8 PM Chicago = 02:00 UTC next day


def test_the_ics_file_escapes_text_and_uses_crlf():
    ev = calendar_links.event({**VIEW, "title": "Drinks, then dinner"})
    text = calendar_links.ics(ev)
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "SUMMARY:Drinks\\, then dinner at Beta Grill" in text and "UID:b1@seatall" in text


def test_nothing_to_add_without_an_upcoming_booking():
    assert calendar_links.event({**VIEW, "bookings": []}) is None
    assert calendar_links.event({**VIEW, "is_past": True}) is None
    assert calendar_links.event({**VIEW, "status": "cancelled"}) is None
    cancelled = {**VIEW["bookings"][0], "status": "cancelled"}
    assert calendar_links.event({**VIEW, "bookings": [cancelled]}) is None
