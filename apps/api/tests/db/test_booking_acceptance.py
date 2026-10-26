"""BK6: the situations the booking service must survive, against the real service on Postgres."""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
from sqlalchemy import create_engine, select, text

from app.agents.tools import book_reservation, cancel_booking, rank_venues
from app.db.models import Booking
from app.db.session import session_scope
from app.services import booking_provider
from tests.db.conftest import SERVICE_KEY, provider_env, start_provider
from tests.db.confirm import confirm_flow, later, vote
from tests.db.test_booking_sync import DAY, OTHER, VENUE, ALBERTO, BESTE, booking_of, cfg, new_booking

KEY = {"X-Service-Key": SERVICE_KEY}


@pytest.fixture(autouse=True)
def database(seeded):
    """Every test here needs the migrated, seeded database."""


@pytest.fixture
def own_provider(monkeypatch):
    """A booking service of this test's own (so the test may stop and start it), emptied first."""
    proc, url = start_provider()
    requests.post(url + "/v1/debug/reset", headers=KEY, timeout=5).raise_for_status()
    monkeypatch.setenv("BOOKING_PROVIDER_URL", url)
    monkeypatch.setenv("BOOKING_PROVIDER_KEY", SERVICE_KEY)
    handle = {"proc": proc, "url": url}
    yield handle
    handle["proc"].terminate()


def test_a_booking_survives_a_restart_of_the_booking_service_and_can_be_cancelled(own_provider):
    """The failure that motivated BK1-BK3: the service restarted and SeatAll's reservation vanished."""
    plan_id, _, code = new_booking("acc-restart")
    port = int(own_provider["url"].rsplit(":", 1)[1])

    own_provider["proc"].terminate()
    own_provider["proc"].wait()
    with pytest.raises(booking_provider.ProviderUnavailable):
        booking_provider.get_reservation(booking_of(plan_id).external_ref)          # really down
    assert booking_of(plan_id).status == "confirmed"                               # and SeatAll changed nothing

    own_provider["proc"], _ = start_provider(port)
    reservation = booking_provider.get_reservation(booking_of(plan_id).external_ref)
    assert reservation["status"] == "confirmed" and reservation["confirmation_code"] == code

    out = confirm_flow(cancel_booking, cfg("acc-restart"))
    assert out["cancelled"] is True
    assert booking_provider.get_reservation(booking_of(plan_id).external_ref)["status"] == "cancelled"
    assert booking_of(plan_id).status == "cancelled"


def test_two_service_processes_on_one_database_never_oversell_a_slot(own_provider):
    other = start_provider()
    try:
        urls = [own_provider["url"], other[1]]
        place = {"place_id": "acc-two", "name": "Two Process Cafe", "address": "1 A St"}
        venue = requests.post(urls[0] + "/v1/demo/venues", json=place, headers=KEY, timeout=5).json()
        assert requests.post(urls[1] + "/v1/demo/venues", json=place, headers=KEY, timeout=5).json() == venue   # one inventory
        slots = requests.get(urls[0] + "/v1/availability", headers=KEY, timeout=5,
                             params={"venue_id": venue["venue_id"], "date": DAY, "party_size": 2}).json()["slots"]
        slot = slots[0]
        assert slot["remaining_capacity"] == 12

        def hold(i):
            r = requests.post(urls[i % 2] + "/v1/holds", headers={**KEY, "Idempotency-Key": f"two-{i}"}, timeout=10,
                              json={"slot_id": slot["slot_id"], "user_id": f"u{i}", "party_size": 2})
            return r.status_code, r.json().get("error", {}).get("code")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(hold, range(30)))

        assert sum(1 for code, _ in results if code == 201) == 6
        assert {err for code, err in results if code != 201} == {"slot_unavailable"}
        engine = create_engine(provider_env()["BOOKING_DATABASE_URL"])
        with engine.connect() as conn:
            row = conn.execute(text("SELECT remaining_capacity, total_capacity FROM booking.slots WHERE slot_id = :s"),
                               {"s": slot["slot_id"]}).one()
            held = conn.execute(text("SELECT coalesce(sum(party_size), 0) FROM booking.holds "
                                     "WHERE slot_id = :s AND status = 'held'"), {"s": slot["slot_id"]}).scalar_one()
        engine.dispose()
        assert (row.remaining_capacity, held) == (0, 12)
    finally:
        other[0].terminate()


def test_double_tapping_yes_books_once(own_provider):
    chat = "acc-double"
    from app.persistence.plans import record_participants
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    option = rank_venues.func(venues=[VENUE], config=cfg(chat))["ranked_venues"][0]["option_id"]
    vote(chat, ALBERTO, option)
    args = dict(option_id=option, date=DAY, time_of_day="8pm", party_size=2, phone="312-555-0101")
    proposal = book_reservation.func(**args, config=cfg(chat))
    assert proposal["reason"] == "needs_confirmation"
    time.sleep(0.02)
    yes = later(cfg(chat))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: book_reservation.func(**args, config=yes), range(2)))

    assert sum(1 for r in results if r.get("booked")) == 1, results
    with session_scope() as s:
        confirmed = s.scalars(select(Booking).where(Booking.status == "confirmed")).all()
    assert len(confirmed) == 1
    state = requests.get(own_provider["url"] + "/v1/debug/state", headers=KEY, timeout=5).json()
    assert state["reservations_by_status"].get("confirmed") == 1                   # one table at the venue, too


def test_a_slot_that_fills_up_before_we_book_leaves_nothing_behind(own_provider, monkeypatch):
    chat = "acc-vanish"
    from app.persistence.plans import record_participants
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    option = rank_venues.func(venues=[OTHER], config=cfg(chat))["ranked_venues"][0]["option_id"]
    vote(chat, ALBERTO, option)
    args = dict(option_id=option, date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101")

    def full(*a, **k):
        raise booking_provider.ProviderError(409, "slot_unavailable", "The slot no longer has enough capacity for this party.")
    real = booking_provider.create_hold
    monkeypatch.setattr(booking_provider, "create_hold", full)                      # someone took the last seats
    out = confirm_flow(book_reservation, cfg(chat), **args)
    assert out["booked"] is False and out["reason"] == "slot_unavailable"
    with session_scope() as s:
        assert s.scalars(select(Booking).where(Booking.option_id == uuid.UUID(option))).all() == []   # nothing recorded

    # And when the confirmation fails after the hold was taken, the hold is given back.
    monkeypatch.setattr(booking_provider, "create_hold", real)
    def expired(*a, **k):
        raise booking_provider.ProviderError(410, "hold_expired", "The hold has expired.")
    monkeypatch.setattr(booking_provider, "confirm_reservation", expired)
    out = confirm_flow(book_reservation, cfg(chat), **args)
    assert out["booked"] is False and out["reason"] == "hold_expired"
    state = requests.get(own_provider["url"] + "/v1/debug/state", headers=KEY, timeout=5).json()
    assert state["holds_by_status"] == {"released": 1}                              # nothing left holding seats
    slots = requests.get(own_provider["url"] + "/v1/availability", headers=KEY, timeout=5, params={
        "venue_id": booking_provider.register_venue({**OTHER, "place_id": "pl-sync-2", "name": OTHER["name"]})["venue_id"],
        "date": DAY, "party_size": 1}).json()["slots"]
    assert all(s["remaining_capacity"] in (12, 16, 20) for s in slots)               # full capacity again
