"""BK5: SeatAll keeps its booking in step with the provider, including when the venue cancels.

Runs against the real booking service started by the `provider` fixture (see conftest.py)."""

from datetime import datetime, timedelta, timezone

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import plan_context
from app.agents.tools import book_reservation, cancel_booking, rank_venues
from app.db.models import Booking, Message, Notification, Plan, PlanOption
from app.db.session import session_scope
from app.persistence.plans import record_participants
from app.services import booking_provider, booking_sync, clock
from scripts.seed import sid
from tests.db.confirm import confirm_flow, vote

ALBERTO = str(sid("user", "alberto"))
BESTE = str(sid("user", "beste"))
VENUE = {"place_id": "pl-sync", "name": "Sync Bistro", "address": "9 Z St", "rating": 4.5, "price_level": "PRICE_LEVEL_EXPENSIVE"}
OTHER = {"place_id": "pl-sync-2", "name": "Second Choice", "address": "10 Z St", "rating": 4.1, "price_level": "PRICE_LEVEL_MODERATE"}
DAY = (clock.today_in("America/Chicago") + timedelta(days=3)).isoformat()


def cfg(chat):
    return {"configurable": {"user_id": ALBERTO, "thread_id": chat}}


@pytest.fixture(scope="module", autouse=True)
def database_and_provider(seeded, provider):
    """Every test here needs the migrated, seeded database and the running booking service."""


@pytest.fixture(scope="module")
def client():
    return TestClient(__import__("main").app)


def new_booking(chat, venue=VENUE, time_of_day="6:30pm"):
    """A plan of Alberto and Beste with a confirmed booking; returns (plan_id, option_id, confirmation)."""
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    ranked = rank_venues.func(venues=[venue, OTHER], config=cfg(chat))["ranked_venues"]
    option = next(v["option_id"] for v in ranked if v["name"] == venue["name"])
    vote(chat, ALBERTO, option)                                   # the vote rule: one vote, the top choice
    out = confirm_flow(book_reservation, cfg(chat), option_id=option, date=DAY, time_of_day=time_of_day,
                       party_size=2, phone="312-555-0101")
    assert out["booked"] is True, out
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        return str(plan.id), option, out["confirmation_code"]


def booking_of(plan_id, status=None):
    with session_scope() as s:
        q = select(Booking).where(Booking.plan_id == plan_id).order_by(Booking.created_at.desc())
        if status:
            q = q.where(Booking.status == status)
        b = s.scalars(q).first()
        s.expunge(b)
        return b


def provider_headers():
    import os
    return {"X-Service-Key": os.environ["BOOKING_PROVIDER_KEY"]}


def venue_cancels(provider, booking, reason=None):
    r = requests.post(f"{provider}/v1/demo/reservations/{booking.external_ref}/venue-cancel",
                      json={"reason": reason}, headers=provider_headers(), timeout=5)
    assert r.status_code == 200, r.text


def test_a_confirmed_booking_records_what_the_provider_said(provider):
    plan_id, option, code = new_booking("sync-chat-1")
    b = booking_of(plan_id)
    assert (b.status, b.provider_status, b.currency, b.special_requests) == ("confirmed", "confirmed", "USD", None)
    assert b.end_at - b.start_at == timedelta(minutes=90)
    assert b.confirmed_at and b.last_synced_at and b.provider_slot_id.startswith("slot_") and b.cancelled_at is None
    assert b.confirmation_number == code and b.cancellation_fee_cents is None


def test_cancelling_ourselves_records_the_fee_and_time(provider):
    plan_id, _, _ = new_booking("sync-chat-2")
    confirm_flow(cancel_booking, cfg("sync-chat-2"))
    b = booking_of(plan_id)
    assert (b.status, b.provider_status, b.cancelled_reason, b.cancellation_fee_cents) == ("cancelled", "cancelled", "by_user", 0)
    assert b.cancelled_at is not None


def test_nothing_changes_while_the_provider_agrees_and_it_is_asked_only_now_and_then(provider, monkeypatch):
    plan_id, _, _ = new_booking("sync-chat-3")
    calls = []
    real = booking_provider.get_reservation
    monkeypatch.setattr(booking_provider, "get_reservation", lambda rid: calls.append(rid) or real(rid))

    assert booking_sync.reconcile_plan(plan_id) is None and calls == []            # just synced: no call
    assert booking_sync.reconcile_plan(plan_id, force=True) is None and len(calls) == 1   # asked, still confirmed
    with session_scope() as s:
        s.get(Booking, booking_of(plan_id).id).last_synced_at = datetime.now(timezone.utc) - timedelta(minutes=6)
    assert booking_sync.reconcile_plan(plan_id) is None and len(calls) == 2        # stale: asked again
    assert booking_of(plan_id).status == "confirmed"


def test_when_the_venue_cancels_seatall_notices_and_the_plan_can_be_rebooked(provider, client):
    plan_id, option, _ = new_booking("sync-chat-4")
    before = booking_of(plan_id)
    venue_cancels(provider, before, "kitchen closed")

    found = booking_sync.reconcile_plan(plan_id, force=True)
    assert found["cancelled_by"] == "venue" and found["reason"] == "kitchen closed" and found["venue"] == "Sync Bistro"

    b = booking_of(plan_id)
    assert (b.status, b.provider_status, b.cancelled_reason, b.cancellation_fee_cents) == ("cancelled", "cancelled", "by_venue", 0)
    with session_scope() as s:
        plan = s.get(Plan, plan_id)
        assert plan.status == "planning" and plan.selected_option_id is None and plan.cancelled_at is None
        assert plan.version > 1
        assert s.scalar(select(PlanOption.id).where(PlanOption.plan_id == plan.id, PlanOption.name == "Sync Bistro"))  # options kept
        say = [m.text for m in s.scalars(select(Message).where(Message.plan_id == plan.id, Message.sender_type == "system"))]
        assert any("Sync Bistro cancelled the reservation" in t and "kitchen closed" in t and "Nobody was charged" in t for t in say)
        told = s.scalars(select(Notification).where(Notification.plan_id == plan.id, Notification.type == "booking_cancelled")).all()
        assert {str(n.user_id) for n in told} == {ALBERTO, BESTE}                  # everyone, including the organizer

    assert booking_sync.reconcile_plan(plan_id, force=True) is None                # noticing twice does nothing more
    with session_scope() as s:
        assert len(s.scalars(select(Notification).where(Notification.plan_id == plan_id, Notification.type == "booking_cancelled")).all()) == 2

    # the agent is told what happened, and the organizer can book again
    block = plan_context.build("sync-chat-4", plan_id, ALBERTO)
    assert "The venue cancelled the earlier reservation at Sync Bistro" in block and "nobody was charged" in block
    # the place is labelled for the vote list (votes kept), and booking it again clears the label (QA B-02)
    label = lambda: {o["name"]: o["venue_cancelled_at"] for o in client.get(f"/api/plans/{plan_id}", params={"user_id": BESTE}).json()["options"]}
    assert label()["Sync Bistro"] and label()["Second Choice"] is None
    again = confirm_flow(book_reservation, cfg("sync-chat-4"), option_id=option, date=DAY, time_of_day="8pm", party_size=2,
                         phone="312-555-0101")
    assert again["booked"] is True
    assert booking_of(plan_id, "confirmed").external_ref != before.external_ref
    assert label()["Sync Bistro"] is None


def test_viewing_the_plan_notices_a_cancellation(provider, client, monkeypatch):
    plan_id, _, _ = new_booking("sync-chat-5")
    venue_cancels(provider, booking_of(plan_id))
    with session_scope() as s:
        s.get(Booking, booking_of(plan_id).id).last_synced_at = datetime.now(timezone.utc) - timedelta(minutes=10)

    view = client.get(f"/api/plans/{plan_id}", params={"user_id": BESTE}).json()
    assert view["status"] == "planning"
    assert [(b["status"], b["cancelled_reason"], b["cancellation_fee_cents"]) for b in view["bookings"]] == [("cancelled", "by_venue", 0)]


def test_booking_again_is_not_refused_just_because_we_had_not_looked_yet(provider):
    plan_id, option, _ = new_booking("sync-chat-6")
    venue_cancels(provider, booking_of(plan_id))                                   # SeatAll has not noticed yet (it synced a moment ago)
    again = confirm_flow(book_reservation, cfg("sync-chat-6"), option_id=option, date=DAY, time_of_day="8pm",
                         party_size=2, phone="312-555-0101")
    assert again["booked"] is True
    assert booking_of(plan_id, "confirmed") is not None                                # book() looks first, so a stale read cannot block it


def test_a_provider_that_does_not_answer_changes_nothing(provider, monkeypatch):
    plan_id, _, _ = new_booking("sync-chat-7")
    def down(rid):
        raise booking_provider.ProviderUnavailable("down")
    monkeypatch.setattr(booking_provider, "get_reservation", down)
    assert booking_sync.reconcile_plan(plan_id, force=True) is None
    assert booking_of(plan_id).status == "confirmed"


def test_the_demo_endpoint_is_off_unless_enabled_and_only_for_plan_members(provider, client, monkeypatch):
    plan_id, _, _ = new_booking("sync-chat-8")
    url = f"/api/demo/plans/{plan_id}/venue-cancel"
    monkeypatch.delenv("SEATALL_DEMO_TOOLS", raising=False)
    assert client.post(url, params={"user_id": ALBERTO}).status_code == 404
    assert booking_of(plan_id).status == "confirmed"

    monkeypatch.setenv("SEATALL_DEMO_TOOLS", "true")
    outsider = str(sid("user", "minhae"))
    assert client.post(url, params={"user_id": outsider}).status_code == 403
    done = client.post(url, params={"user_id": BESTE, "reason": "power cut"})
    assert done.status_code == 200 and done.json()["noticed"]["reason"] == "power cut"
    assert booking_of(plan_id).cancelled_reason == "by_venue"
    assert client.post(url, params={"user_id": BESTE}).status_code == 404          # nothing confirmed left
