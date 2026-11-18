"""S7c gate: tables are checked and booked through apps/fake_booking, guarded by the plan tables.

Starts the real demo provider on a free port (needs `make booking` run once to create its venv).
Run with local Postgres up:  make test-db
"""

import os
import socket
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
import requests
from sqlalchemy import select

from app.agents.tools import book_reservation, check_table_availability, rank_venues
from app.db.models import PlanOption, Booking, Plan
from app.db.session import session_scope
from app.services import clock
from scripts.seed import sid
from tests.db.confirm import confirm_flow, later, vote

ALBERTO = str(sid("user", "alberto"))
BESTE = str(sid("user", "beste"))
CHAT = "booking-chat-1"          # a private chat of Alberto's
CHEAP = {"place_id": "pl-cheap", "name": "Cheap Eats", "address": "1 A St", "rating": 4.4, "price_level": "PRICE_LEVEL_MODERATE"}
FANCY = {"place_id": "pl-fancy", "name": "Fancy Place", "address": "2 B St", "rating": 4.7, "price_level": "PRICE_LEVEL_EXPENSIVE"}
DAY = (clock.today_in("America/Chicago") + timedelta(days=2)).isoformat()


def cfg(user=ALBERTO, chat=CHAT):
    return {"configurable": {"user_id": user, "thread_id": chat}}


@pytest.fixture(scope="module")
def options(seeded, provider):
    out = rank_venues.func(venues=[FANCY, CHEAP], config=cfg())["ranked_venues"]
    return {v["name"]: v["option_id"] for v in out}


def check(option, time_of_day="6:30pm", party_size=4, date=DAY):
    return check_table_availability.func(option_id=option, date=date, time_of_day=time_of_day, party_size=party_size, config=cfg())


def book(option, user=ALBERTO, **kw):
    """Book the way a conversation does: the tool proposes, the person says yes, the same call goes through."""
    args = dict(date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101")
    return confirm_flow(book_reservation, cfg(user), option_id=option, **{**args, **kw})


def test_check_table_statuses(options):
    opt = options["Cheap Eats"]
    assert check(opt)["status"] == "available"
    full = check(opt, time_of_day="7pm")                       # nearest slot is 30 min away
    assert full["status"] == "no_table_at_time" and "18:30" in full["alternatives"]
    assert check(opt, time_of_day=None)["status"] == "needs_time"
    assert check(opt, party_size=12)["status"] == "party_over_max"
    assert check(opt, date="2020-01-01")["status"] == "no_tables_that_day"
    assert check("not-an-option")["status"] == "error"


def test_booking_guardrails(options):
    opt = options["Cheap Eats"]
    first = book_reservation.func(option_id=opt, date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101", config=cfg())
    assert first["reason"] == "needs_confirmation" and first["booked"] is False        # even with confirmed=True the first call never books
    assert book(opt, user=BESTE)["reason"] == "not_organizer"            # not this plan's organizer
    assert book("00000000-0000-0000-0000-000000000000")["reason"] == "unknown_option"
    assert book(opt, phone=None)["missing"] == ["phone"]
    assert book(opt, time_of_day="7pm")["reason"] == "no_table_at_time"
    assert book(opt, date="2020-01-01")["reason"] == "date_in_past"
    with session_scope() as s:
        assert s.query(Booking).count() == 0                              # nothing leaked through


def test_a_day_with_no_open_tables_is_said_as_such_when_booking(options, monkeypatch):
    """Found reviewing batch 3: a day with no tables came back as "no table at that time" with no other times."""
    from app.services import booking_flow
    monkeypatch.setattr(booking_flow, "_open_slots", lambda place, date, party: ({"name": "Cheap Eats"}, []))
    out = book(options["Cheap Eats"])
    assert out["reason"] == "no_tables_that_day" and out["alternatives"] == []


def test_policy_must_be_accepted_then_booking_is_recorded(options):
    fancy = options["Fancy Place"]
    proposal = book_reservation.func(option_id=fancy, date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101", config=cfg())
    assert proposal["reason"] == "needs_confirmation" and "$20 fee" in proposal["confirmation"]["summary"]   # the fee is in what they approve

    done = book(fancy)
    assert done["booked"] is True and done["confirmation_code"] and done["time"] == "18:30"

    with session_scope() as s:
        (b,) = s.scalars(select(Booking)).all()
        plan = s.get(Plan, b.plan_id)
        assert (b.status, b.provider, b.party_size, b.booking_phone_e164) == ("confirmed", "mock", 4, "+13125550101")
        assert b.confirmation_number == done["confirmation_code"] and b.external_ref and b.provider_hold_id
        assert b.cancellation_policy["fee_cents"] == 2000 and b.idempotency_key
        assert plan.status == "booked" and str(plan.selected_option_id) == fancy and plan.start_at == b.start_at

    assert book(fancy)["reason"] == "plan_already_booked"


def test_no_policy_venue_books_without_acceptance(options, seeded):
    chat = "booking-chat-2"
    opt = {v["name"]: v["option_id"] for v in rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"]}["Cheap Eats"]
    out = confirm_flow(book_reservation, cfg(chat=chat), option_id=opt, date=DAY, time_of_day="20:00", party_size=2,
                       phone="+1 (312) 555-0199")
    assert out["booked"] is True and out["cancellation_policy"] is None
    with session_scope() as s:
        assert s.scalar(select(Booking.cancellation_policy).where(Booking.external_ref.is_not(None), Booking.party_size == 2)) is None


def test_provider_down_is_reported_not_raised(options, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_URL", "http://127.0.0.1:1")
    assert check(options["Cheap Eats"])["status"] == "timeout"
    assert book(options["Cheap Eats"])["reason"] in ("timeout", "plan_already_booked")


# ── S7d: cancel ──────────────────────────────────────────────────────────────
from app.agents.tools import cancel_booking          # noqa: E402
from app.db.models import Message                    # noqa: E402
from app.services import booking_provider            # noqa: E402


def test_cancel_previews_the_policy_and_fee_before_anything_changes(options, monkeypatch):
    assert cancel_booking.func(config=cfg(BESTE))["reason"] == "not_organizer"

    early = cancel_booking.func(config=cfg())
    assert early["needs_confirmation"] and early["fee_cents"] == 0 and early["cancellation_policy"]["fee_cents"] == 2000

    real = booking_provider.get_reservation
    monkeypatch.setattr(booking_provider, "get_reservation",
                        lambda rid: {**real(rid), "free_cancellation_until": "2020-01-01T00:00:00Z"})
    assert cancel_booking.func(config=cfg())["fee_cents"] == 2000     # inside the late window
    with session_scope() as s:
        assert s.query(Booking).filter_by(status="confirmed").count() == 2             # preview changed nothing


def test_confirmed_cancel_updates_booking_plan_and_posts_a_system_message(options):
    first = cancel_booking.func(config=cfg())
    assert first["needs_confirmation"] is True and first.get("cancelled") is not True       # asking to cancel never cancels
    out = confirm_flow(cancel_booking, cfg())
    assert out["cancelled"] is True and out["venue_name"] == "Fancy Place"
    with session_scope() as s:
        # cancelling the booking keeps the plan: back to planning with its options and votes (the plan used to end too)
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT, Plan.status == "planning"))
        b = s.scalar(select(Booking).where(Booking.plan_id == plan.id))
        assert (b.status, b.cancelled_reason) == ("cancelled", "by_user") and plan.cancelled_at is None
        assert plan.selected_option_id is None and s.query(PlanOption).filter_by(plan_id=plan.id).count() > 0
        texts = [m.text for m in s.scalars(select(Message).where(Message.plan_id == plan.id, Message.sender_type == "system").order_by(Message.id))]
        assert "booked Fancy Place" in texts[0] and "cancelled" in texts[1]             # booked, then cancelled, in the thread
    assert cancel_booking.func(config=cfg())["reason"] == "no_booking"  # nothing left to cancel

    # the chat can plan and book again
    again = rank_venues.func(venues=[CHEAP], config=cfg())["ranked_venues"][0]["option_id"]
    assert book(again, time_of_day="8pm")["booked"] is True


def test_cancel_endpoint_is_organizer_only_and_previews_without_confirm(options):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == "booking-chat-2"))
    url = f"/api/plans/{plan.id}/cancel"
    assert client.post(url, params={"user_id": BESTE, "confirm": True}).status_code == 403
    assert client.post(url, params={"user_id": ALBERTO}).json()["needs_confirmation"] is True
    assert client.post(url, params={"user_id": ALBERTO, "confirm": True}).json()["cancelled"] is True
    assert client.post(url, params={"user_id": ALBERTO, "confirm": True}).status_code == 404


# ── T13: everyone in the plan hears about it ─────────────────────────────────
def test_booking_and_cancelling_notify_the_other_people_and_post_to_the_chat(options, seeded):
    from app.db.models import Message, Notification
    from app.persistence.plans import record_participants
    chat = "booking-chat-3"
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    opt = rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"][0]["option_id"]
    vote(chat, ALBERTO, opt)
    out = confirm_flow(book_reservation, cfg(chat=chat), option_id=opt, date=DAY, time_of_day="6:30pm", party_size=2,
                       phone="312-555-0101")
    assert out["booked"] is True

    with session_scope() as s:
        note = s.scalars(select(Notification).where(Notification.type == "booking_confirmed",
                                                    Notification.plan_id == s.scalar(select(Plan.id).where(Plan.thread_id == chat)))).all()
        assert [(str(n.user_id), n.plan_id is not None) for n in note] == [(BESTE, True)]       # Beste, not the booker
        assert out["confirmation_code"] in note[0].body and "Alberto booked Cheap Eats" in note[0].body
        plan_id = s.scalar(select(Plan.id).where(Plan.thread_id == chat))
        system = s.scalars(select(Message).where(Message.plan_id == plan_id, Message.sender_type == "system")).all()
        booked = [m for m in system if "Alberto booked Cheap Eats" in m.text]
        assert len(booked) == 1                                                                     # posted in the chat thread
        assert [m.text for m in system if m not in booked and "voted for" not in m.text] == \
            ["Alberto invited Beste to this plan."]                                                # S22c: the invite

    confirm_flow(cancel_booking, cfg(chat=chat))
    with session_scope() as s:
        assert [str(n.user_id) for n in s.scalars(select(Notification).where(
            Notification.type == "booking_cancelled", Notification.plan_id == s.scalar(select(Plan.id).where(Plan.thread_id == chat))))] == [BESTE]


def test_a_place_that_isnt_a_restaurant_has_no_table_to_check_or_book(options):
    # audit H2: a bowling alley that became an option (search_places + rank_venues) got the demo's dinner seatings
    # reported as tables, and could be booked; the scout's rule now guards every table path
    from app.agents.tools import book_reservation, check_table_availability
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        lanes = PlanOption(plan_id=plan.id, source="google_places", external_id="lanes-1", name="Lucky Lanes", rank=9,
                           match_score=80, snapshot={"type": "bowling_alley"})
        s.add(lanes); s.flush(); lanes_id = str(lanes.id)
    checked = check_table_availability.func(option_id=lanes_id, date=DAY, time_of_day="18:30", party_size=2, config=cfg())
    assert checked["status"] == "not_a_restaurant" and "no table to check or book" in checked["message"]
    booked = book_reservation.func(option_id=lanes_id, date=DAY, time_of_day="18:30", party_size=2, phone="+13125550101",
                                   config=cfg())
    assert booked["booked"] is False and booked["reason"] == "not_a_restaurant"


def test_a_yes_books_exactly_what_was_proposed_whatever_the_model_passes_then(options):
    # audit H9: at the organizer's yes the model had to repeat every detail from a trimmed history, and booking
    # failed with "an issue with the option ID". The stored proposal is what gets booked.
    import time
    opt = options["Cheap Eats"]
    with session_scope() as s:
        for b in s.query(Booking).filter(Booking.status.in_(("held", "confirmed"))):
            b.status = "cancelled"                                         # a clean slate for this plan
        s.scalar(select(Plan).where(Plan.thread_id == CHAT)).status = "planning"
    proposal = book_reservation.func(option_id=opt, date=DAY, time_of_day="6:30pm", party_size=2, phone="312-555-0101",
                                     config=cfg())
    assert proposal["reason"] == "needs_confirmation"
    time.sleep(0.02)
    done = book_reservation.func(option_id="00000000-0000-0000-0000-000000000000", config=later(cfg(), "yes"))
    assert done["booked"] is True                                          # the wrong id and the missing day didn't matter
    with session_scope() as s:
        booking = s.query(Booking).filter_by(status="confirmed").one()
        assert str(booking.option_id) == opt and booking.party_size == 2


def test_moving_the_time_rechecks_the_places_on_the_plan(seeded, provider, monkeypatch):
    """Found reviewing batch 3: an agreed place was only re-checked at Book. Now the time change itself says which
    places have no table then (and nothing when the time did not move)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.agents import tools
    from app.services import booking_flow
    chat = "booking-recheck"
    rank_venues.func(venues=[FANCY, CHEAP], config=cfg(chat=chat))
    tz = ZoneInfo("America/Chicago")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan_id = str(plan.id)
        plan.party_size, plan.start_at = 4, datetime.fromisoformat(f"{DAY}T18:30").replace(tzinfo=tz)
    before = booking_flow.recheck_options(plan_id)
    assert {r["name"]: (r["status"], r.get("time")) for r in before} == {
        "Cheap Eats": ("available", "18:30"), "Fancy Place": ("available", "18:30")}

    def move():
        with session_scope() as s:
            s.get(Plan, plan.id).start_at = datetime.fromisoformat(f"{DAY}T19:00").replace(tzinfo=tz)
        return {"done": True}
    monkeypatch.setattr(booking_flow, "_open_slots", lambda place, date, party: ({"name": place["name"]}, []))
    out = tools._moved(plan_id, move)
    assert {r["name"]: r["status"] for r in out["tables_at_new_time"]} == {"Cheap Eats": "no_tables_that_day",
                                                                          "Fancy Place": "no_tables_that_day"}
    assert "tables_at_new_time" not in tools._moved(plan_id, lambda: {"done": False})          # nothing moved


def test_a_move_says_which_places_have_a_table_before_the_go_ahead(seeded, provider):
    """"Sounds good but let's make it 10pm": the move's summary already says the places have no table at 10 and which
    times they do have, so the organizer can pick one before agreeing (the check used to come only after the move)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.agents import tools
    from tests.db.confirm import later
    chat = "booking-move-before-yes"
    rank_venues.func(venues=[FANCY, CHEAP], config=cfg(chat=chat))
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.party_size = 4
        plan.start_at = datetime.fromisoformat(f"{DAY}T18:30").replace(tzinfo=ZoneInfo("America/Chicago"))
        plan_id, before = str(plan.id), plan.start_at
    out = tools.set_plan_time.func(time_of_day="10pm", config=later(cfg(chat=chat), "let's make it 10pm"))
    assert out["needs_confirmation"] is True
    tables = {r["name"]: r for r in out["tables_at_new_time"]}
    assert set(tables) == {"Cheap Eats", "Fancy Place"}
    assert all(r["status"] == "no_table_at_time" and r["alternatives"] for r in tables.values())   # 22:00 isn't a seating
    assert all(r["alternatives"][0] == "21:30" for r in tables.values())                           # the closest first
    with session_scope() as s:
        assert s.get(Plan, plan.id).start_at == before                                              # nothing moved yet


def test_the_phone_given_at_a_booking_is_remembered_for_the_next(options, seeded):
    """(Last: it adds bookings the tests above count.) Beste had to give her number for every booking: the first booking saves it when the profile has none, the next
    one uses it without asking, and a number given for one booking never replaces a saved one."""
    from app.db.models import User
    import uuid as _uuid_mod
    with session_scope() as s:
        assert s.get(User, _uuid_mod.UUID(ALBERTO)).phone_e164 == "+13125550101"    # saved by an earlier booking
    chat = "booking-chat-phone"
    opt = {v["name"]: v["option_id"] for v in rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"]}["Cheap Eats"]
    out = confirm_flow(book_reservation, cfg(chat=chat), option_id=opt, date=DAY, time_of_day="17:00", party_size=2)
    assert out["booked"] is True                                                    # no phone passed, none asked for
    chat = "booking-chat-phone-2"
    opt = {v["name"]: v["option_id"] for v in rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"]}["Cheap Eats"]
    assert confirm_flow(book_reservation, cfg(chat=chat), option_id=opt, date=DAY, time_of_day="21:30", party_size=2,
                        phone="312-555-0177")["booked"] is True
    with session_scope() as s:
        assert s.get(User, _uuid_mod.UUID(ALBERTO)).phone_e164 == "+13125550101"
        assert s.scalar(select(Booking.booking_phone_e164).where(Booking.party_size == 2, Booking.plan_id.in_(
            select(Plan.id).where(Plan.thread_id == chat)))) == "+13125550177"       # that booking used the number given
