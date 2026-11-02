"""The Book button's endpoint: preview first, then book on the organizer's own click."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues
from app.db.models import Booking, Plan, User
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid
from tests.db.confirm import vote
from tests.db.test_booking_sync import ALBERTO, BESTE, DAY, OTHER, VENUE, cfg


@pytest.fixture(scope="module", autouse=True)
def database_and_provider(seeded, provider):
    """The migrated, seeded database and the running booking service."""


@pytest.fixture(scope="module")
def client():
    return TestClient(__import__("main").app)


def make_plan(chat, venue=VENUE, at="18:30"):
    """A plan of Alberto (organizer) and Beste, with a day and time set and one ranked option."""
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    option = rank_venues.func(venues=[venue], config=cfg(chat))["ranked_venues"][0]["option_id"]
    vote(chat, ALBERTO, option)                                   # the vote rule: one vote, the top choice
    start = datetime.fromisoformat(f"{DAY}T{at}:00").replace(tzinfo=ZoneInfo("America/Chicago"))
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.start_at, plan.party_size = start, 2
        return str(plan.id), option


def bookings():
    with session_scope() as s:
        return s.scalars(select(Booking)).all()


def test_preview_says_what_would_be_booked_and_books_nothing(client):
    plan, option = make_plan("book-ep-1")
    before = len(bookings())
    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO}, json={"option_id": option, "phone": "312-555-0101"})
    assert r.status_code == 200
    body = r.json()
    assert body["booked"] is False and body["reason"] == "needs_confirmation"
    summary = body["confirmation"]["summary"]
    assert "Sync Bistro" in summary and "6:30 PM" in summary and "for 2" in summary and "$20 fee" in summary   # the fee is in what they approve
    policy = body["cancellation_policy"]                               # and as data, for the booking sheet's timeline
    assert policy["fee_cents"] == 2000 and policy["free_cancellation_hours"] > 0
    assert len(bookings()) == before


def test_only_the_organizer_can_book_and_the_option_must_belong_to_the_plan(client):
    plan, option = make_plan("book-ep-2")
    assert client.post(f"/api/plans/{plan}/book", params={"user_id": BESTE}, json={"option_id": option, "confirm": True}).status_code == 403
    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO},
                    json={"option_id": "00000000-0000-0000-0000-000000000000", "confirm": True})
    assert r.status_code == 404
    assert client.post("/api/plans/00000000-0000-0000-0000-000000000000/book", params={"user_id": ALBERTO},
                       json={"option_id": option}).status_code == 404


def test_it_says_what_is_missing_and_offers_other_times_when_full(client):
    plan, option = make_plan("book-ep-3")
    with session_scope() as s:
        user = s.get(User, __import__("uuid").UUID(ALBERTO))
        saved, user.phone_e164 = user.phone_e164, None
    try:
        r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO}, json={"option_id": option}).json()
        assert r["reason"] == "missing_required_slots" and r["missing"] == ["phone"]
    finally:
        with session_scope() as s:
            s.get(User, __import__("uuid").UUID(ALBERTO)).phone_e164 = saved

    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO},
                    json={"option_id": option, "phone": "312-555-0101", "time": "03:00"}).json()
    assert r["reason"] == "no_table_at_time" and "18:30" in r["alternatives"]            # nothing at 3 am: here are the times that exist
    # (11 am was "nothing" until venues got brunch and lunch seatings, PR #43; no venue serves 3 am)


def test_confirm_books_it_once_and_the_plan_becomes_booked(client):
    plan, option = make_plan("book-ep-4", venue=OTHER)
    body = {"option_id": option, "phone": "312-555-0101", "confirm": True}
    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO}, json=body).json()
    assert r["booked"] is True and r["confirmation_code"].startswith("SA-") and r["time"] == "18:30"

    view = client.get(f"/api/plans/{plan}", params={"user_id": BESTE}).json()
    assert view["status"] == "booked" and [b["status"] for b in view["bookings"]] == ["confirmed"]

    again = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO}, json=body).json()
    assert again["booked"] is False and again["reason"] == "plan_already_booked"
    assert len(bookings_for(plan)) == 1


def bookings_for(plan):
    with session_scope() as s:
        return s.scalars(select(Booking).where(Booking.plan_id == __import__("uuid").UUID(plan))).all()


def test_a_booked_plan_can_be_added_to_any_calendar(client):
    plan, option = make_plan("book-ep-cal", venue=OTHER, at="20:00")
    before = client.get(f"/api/plans/{plan}", params={"user_id": BESTE}).json()
    assert before["add_to_calendar"] is None                                # nothing to add before the booking
    assert client.get(f"/api/plans/{plan}/calendar.ics", params={"user_id": BESTE}).status_code == 404
    r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO},
                    json={"option_id": option, "phone": "312-555-0101", "confirm": True}).json()
    assert r["booked"] is True

    link = client.get(f"/api/plans/{plan}", params={"user_id": BESTE}).json()["add_to_calendar"]["google_url"]
    assert link.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE") and "Second+Choice" in link
    assert r["confirmation_code"] in link
    ics = client.get(f"/api/plans/{plan}/calendar.ics", params={"user_id": BESTE})
    assert ics.status_code == 200 and ics.headers["content-type"].startswith("text/calendar")
    assert "SUMMARY:Second Choice" in ics.text and r["confirmation_code"] in ics.text and "DTSTART:" in ics.text
    assert client.get(f"/api/plans/{plan}/calendar.ics", params={"user_id": str(sid("user", "anu"))}).status_code == 403


def test_the_zone_name_is_the_bookings_own_not_todays(client):
    """The summary names the zone of the booking's own date (CST after the clocks go back), not today's: on Oct 28
    a table on Nov 7 said "CDT". The two dates straddle a clock change for part of the year, which is when it shows."""
    from datetime import date, timedelta
    plan, option = make_plan("book-ep-tz", venue=OTHER, at="18:30")
    for ahead in (2, 10):              # the demo booking service has tables 14 days ahead
        day = date.today() + timedelta(days=ahead)
        zone = datetime.combine(day, datetime.min.time().replace(hour=18, minute=30), ZoneInfo("America/Chicago")).strftime("%Z")
        r = client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO},
                        json={"option_id": option, "phone": "312-555-0101", "date": day.isoformat()}).json()
        assert r["reason"] == "needs_confirmation", r
        assert f"6:30 PM {zone}" in r["confirmation"]["summary"], r["confirmation"]["summary"]
