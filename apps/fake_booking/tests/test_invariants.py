"""Rules that must hold however requests interleave (see BOOKING_SERVICE_DATA_MODEL.md, section 6)."""

import random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

from app.errors import BookingError
from app.store import BookingStore, CHICAGO
from tests.conftest import query

NOW = datetime(2026, 8, 5, 12, tzinfo=CHICAGO)


def make_store(price_level="PRICE_LEVEL_MODERATE", clock=None, seed_days=3):
    store = BookingStore(seed_days=seed_days, now_fn=(lambda: clock[0]) if clock else (lambda: NOW))
    venue = store.register_google_place(
        place_id="place", name="Test", address="Test Address", price_level=price_level,
    )
    return store, venue


def first_slot(store, venue, party_size=2, day=None):
    return store.availability(venue["venue_id"], day or NOW.date(), party_size)["slots"][0]


def hold(store, slot, key, party_size=2, user="user_001"):
    return store.create_hold(slot_id=slot["slot_id"], user_id=user, party_size=party_size, idempotency_key=key)


def confirm(store, held, key, user="user_001", accept=True):
    return store.confirm_reservation(
        hold_token=held["hold_token"], user_id=user, guest_name="Guest", guest_email="g@example.com",
        guest_phone=None, special_requests=None, idempotency_key=key, accept_cancellation_policy=accept,
    )


def assert_capacity_consistent():
    """I2: remaining = total - (guests in live holds + guests in confirmed reservations), for every slot."""
    wrong = query("""
        SELECT s.slot_id, s.total_capacity, s.remaining_capacity,
               COALESCE((SELECT sum(party_size) FROM booking.holds h
                         WHERE h.slot_id = s.slot_id AND h.status = 'held'), 0)
             + COALESCE((SELECT sum(party_size) FROM booking.reservations r
                         WHERE r.slot_id = s.slot_id AND r.status = 'confirmed'), 0) AS in_use
        FROM booking.slots s
    """)
    bad = [w for w in wrong if w["total_capacity"] - w["remaining_capacity"] != w["in_use"]]
    assert not bad, bad


def run_parallel(fn, args, workers=8):
    """Run fn on each arg in threads; return (results, errors) with BookingError codes for failures."""
    def call(arg):
        try:
            return ("ok", fn(arg))
        except BookingError as exc:
            return ("error", exc.code)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(call, args))
    return [v for k, v in outcomes if k == "ok"], [v for k, v in outcomes if k == "error"]


def test_concurrent_holds_never_oversell_a_slot():
    store, venue = make_store()
    slot = first_slot(store, venue)  # 17:00, capacity 12
    assert slot["remaining_capacity"] == 12

    holds, errors = run_parallel(lambda i: hold(store, slot, f"k{i}", party_size=2), range(20))

    assert len(holds) == 6 and errors == ["slot_unavailable"] * 14
    assert query("SELECT remaining_capacity FROM booking.slots WHERE slot_id = :s", s=slot["slot_id"]) == [
        {"remaining_capacity": 0}
    ]
    assert_capacity_consistent()


def test_same_key_replayed_concurrently_creates_one_hold():
    store, venue = make_store()
    slot = first_slot(store, venue)

    holds, errors = run_parallel(lambda _: hold(store, slot, "same-key"), range(8))

    assert errors == [] and len({h["hold_id"] for h in holds}) == 1
    assert query("SELECT count(*) AS n FROM booking.holds") == [{"n": 1}]
    assert query("SELECT count(*) AS n FROM booking.idempotency_records") == [{"n": 1}]
    assert_capacity_consistent()


def test_same_key_with_a_different_request_conflicts():
    store, venue = make_store()
    slot = first_slot(store, venue)
    hold(store, slot, "k", party_size=2)
    with pytest.raises(BookingError) as exc:
        hold(store, slot, "k", party_size=3)
    assert exc.value.code == "idempotency_conflict"
    assert_capacity_consistent()


def test_confirmation_replayed_concurrently_creates_one_reservation():
    store, venue = make_store()
    held = hold(store, first_slot(store, venue), "h")

    results, errors = run_parallel(lambda _: confirm(store, held, "same-confirm"), range(8))

    assert errors == [] and len({r["reservation_id"] for r in results}) == 1
    assert query("SELECT count(*) AS n FROM booking.reservations") == [{"n": 1}]
    assert query("SELECT count(*) AS n FROM booking.reservation_events") == [{"n": 1}]
    assert_capacity_consistent()


def test_one_hold_cannot_become_two_reservations():
    store, venue = make_store()
    held = hold(store, first_slot(store, venue), "h")

    results, errors = run_parallel(lambda i: confirm(store, held, f"confirm-{i}"), range(8))

    assert len(results) == 1 and errors == ["hold_already_confirmed"] * 7
    assert query("SELECT count(*) AS n FROM booking.reservations") == [{"n": 1}]
    assert_capacity_consistent()


def test_expiring_the_same_holds_twice_restores_capacity_once():
    clock = [NOW]
    store, venue = make_store(clock=clock)
    slot = first_slot(store, venue)
    for i in range(3):
        hold(store, slot, f"k{i}", party_size=2)
    clock[0] += timedelta(minutes=6)

    run_parallel(lambda _: store.state_summary(), range(8))  # every call sweeps

    assert query("SELECT remaining_capacity, total_capacity FROM booking.slots WHERE slot_id = :s",
                 s=slot["slot_id"]) == [{"remaining_capacity": 12, "total_capacity": 12}]
    assert query("SELECT status, count(*) AS n FROM booking.holds GROUP BY status") == [
        {"status": "expired", "n": 3}
    ]
    assert_capacity_consistent()


def test_cancelling_twice_restores_capacity_and_records_the_fee_once():
    store, venue = make_store(price_level="PRICE_LEVEL_EXPENSIVE")
    slot = first_slot(store, venue)  # today 17:00: inside the free-cancellation window
    reservation = confirm(store, hold(store, slot, "h"), "c")

    results, _ = run_parallel(lambda _: store.cancel_reservation(reservation["reservation_id"]), range(6))

    assert {r["status"] for r in results} == {"cancelled"}
    assert {r["cancellation_fee_charged_cents"] for r in results} == {2000}
    assert query("SELECT count(*) AS n FROM booking.charges") == [{"n": 1}]
    assert query("SELECT count(*) AS n FROM booking.reservation_events WHERE type = 'cancelled'") == [{"n": 1}]
    assert query("SELECT remaining_capacity, total_capacity FROM booking.slots WHERE slot_id = :s",
                 s=slot["slot_id"]) == [{"remaining_capacity": 12, "total_capacity": 12}]
    assert_capacity_consistent()


def test_releasing_a_hold_twice_restores_capacity_once():
    store, venue = make_store()
    slot = first_slot(store, venue)
    held = hold(store, slot, "h", party_size=4)

    results, _ = run_parallel(lambda _: store.release_hold(held["hold_id"]), range(5))

    assert {r["status"] for r in results} == {"released"}
    assert query("SELECT remaining_capacity FROM booking.slots WHERE slot_id = :s", s=slot["slot_id"]) == [
        {"remaining_capacity": 12}
    ]
    with pytest.raises(BookingError) as exc:
        confirm(store, held, "late")
    assert exc.value.code == "hold_released"


def test_a_hold_cannot_be_confirmed_by_someone_else():
    store, venue = make_store()
    held = hold(store, first_slot(store, venue), "h", user="user_001")
    with pytest.raises(BookingError) as exc:
        confirm(store, held, "c", user="user_002")
    assert exc.value.code == "hold_owner_mismatch" and exc.value.status_code == 403


def test_confirming_after_expiry_fails_even_before_any_sweep_ran():
    clock = [NOW]
    store, venue = make_store(clock=clock)
    held = hold(store, first_slot(store, venue), "h")
    clock[0] += timedelta(minutes=6)
    with pytest.raises(BookingError) as exc:
        confirm(store, held, "c")
    assert exc.value.code == "hold_expired" and exc.value.status_code == 410
    assert_capacity_consistent()


def test_a_venue_cancellation_never_charges_the_guest():
    store, venue = make_store(price_level="PRICE_LEVEL_VERY_EXPENSIVE")
    reservation = confirm(store, hold(store, first_slot(store, venue), "h"), "c")

    cancelled = store.cancel_reservation(reservation["reservation_id"], cancelled_by="venue")

    assert cancelled["status"] == "cancelled" and cancelled["cancellation_fee_charged_cents"] == 0
    assert query("SELECT cancelled_by FROM booking.reservations") == [{"cancelled_by": "venue"}]
    assert query("SELECT type, actor FROM booking.reservation_events ORDER BY event_id") == [
        {"type": "confirmed", "actor": "guest"}, {"type": "cancelled", "actor": "venue"},
    ]
    assert query("SELECT count(*) AS n FROM booking.charges") == [{"n": 0}]
    assert_capacity_consistent()


def test_events_record_the_history_of_a_reservation():
    store, venue = make_store(price_level="PRICE_LEVEL_EXPENSIVE")
    reservation = confirm(store, hold(store, first_slot(store, venue), "h"), "c")
    store.cancel_reservation(reservation["reservation_id"])
    events = query("SELECT type, actor, data FROM booking.reservation_events ORDER BY event_id")
    assert [(e["type"], e["actor"]) for e in events] == [("confirmed", "guest"), ("cancelled", "guest")]
    assert events[1]["data"] == {"fee_cents": 2000}


def test_state_survives_a_new_store_as_after_a_restart():
    store, venue = make_store()
    reservation = confirm(store, hold(store, first_slot(store, venue), "h"), "c")

    restarted = BookingStore(seed_days=3, now_fn=lambda: NOW)  # a fresh process would build the same

    assert restarted.get_reservation(reservation["reservation_id"]) == reservation
    cancelled = restarted.cancel_reservation(reservation["reservation_id"])
    assert cancelled["status"] == "cancelled"
    assert_capacity_consistent()


def test_random_mix_of_operations_keeps_capacity_consistent():
    rng = random.Random(7)
    clock = [NOW]
    store, venue = make_store(price_level="PRICE_LEVEL_EXPENSIVE", clock=clock)
    slots = store.availability(venue["venue_id"], NOW.date(), 1)["slots"] + store.availability(
        venue["venue_id"], NOW.date() + timedelta(days=1), 1)["slots"]
    live_holds, reservations = [], []

    for step in range(120):
        action = rng.choice(["hold", "hold", "confirm", "release", "cancel", "wait", "replay"])
        try:
            if action == "hold":
                live_holds.append(hold(store, rng.choice(slots), f"k{step}", party_size=rng.randint(1, 8)))
            elif action == "confirm" and live_holds:
                reservations.append(confirm(store, live_holds.pop(rng.randrange(len(live_holds))), f"c{step}"))
            elif action == "release" and live_holds:
                store.release_hold(live_holds.pop(rng.randrange(len(live_holds)))["hold_id"])
            elif action == "cancel" and reservations:
                store.cancel_reservation(rng.choice(reservations)["reservation_id"])
            elif action == "wait":
                clock[0] += timedelta(minutes=rng.randint(1, 4))
            elif action == "replay" and live_holds:
                held = rng.choice(live_holds)
                assert hold(store, {"slot_id": held["slot_id"]}, f"k-{held['hold_id']}", held["party_size"]) is not None
        except BookingError:
            pass  # expired, full, or conflicting: all legitimate outcomes
        assert_capacity_consistent()


def test_events_can_be_read_after_a_cursor():
    store, venue = make_store()
    reservation = confirm(store, hold(store, first_slot(store, venue), "h"), "c")
    store.cancel_reservation(reservation["reservation_id"], cancelled_by="venue", reason="kitchen closed")

    events = store.list_events(reservation["reservation_id"])
    assert [(e["type"], e["actor"]) for e in events] == [("confirmed", "guest"), ("cancelled", "venue")]
    assert events[1]["data"] == {"fee_cents": 0, "reason": "kitchen closed"}
    assert store.list_events(reservation["reservation_id"], after=events[0]["event_id"]) == [events[1]]
    assert store.list_events(reservation["reservation_id"], after=events[1]["event_id"]) == []
    with pytest.raises(BookingError) as exc:
        store.list_events("res_missing")
    assert exc.value.status_code == 404
