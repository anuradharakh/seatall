from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.errors import BookingError
from app.store import BookingStore, CHICAGO


def test_expired_hold_restores_capacity():
    clock = [datetime(2026, 8, 5, 12, 0, tzinfo=CHICAGO)]
    store = BookingStore(hold_minutes=5, seed_days=2, now_fn=lambda: clock[0])

    venue = store.register_google_place(
        place_id="test_place", name="Test Restaurant", address="Test Address",
    )
    availability = store.availability(venue["venue_id"], clock[0].date(), 4)
    slot = availability["slots"][0]
    starting_capacity = slot["remaining_capacity"]

    hold = store.create_hold(
        slot_id=slot["slot_id"],
        user_id="user_001",
        party_size=4,
        idempotency_key="expire-me",
    )
    assert hold["status"] == "held"

    clock[0] += timedelta(minutes=6)
    after_expiry = store.availability(venue["venue_id"], clock[0].date(), 4)
    same_slot = next(s for s in after_expiry["slots"] if s["slot_id"] == slot["slot_id"])

    assert same_slot["remaining_capacity"] == starting_capacity
    assert store.get_hold(hold["hold_id"])["status"] == "expired"


def test_concurrent_registration_creates_one_inventory():
    store = BookingStore(seed_days=2)

    def register(_):
        return store.register_google_place(
            place_id="same_place", name="Test Restaurant", address="Test Address",
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        venues = list(executor.map(register, range(12)))

    assert len({venue["venue_id"] for venue in venues}) == 1
    assert store.state_summary()["venues"] == 1
    assert store.state_summary()["slots"] == 8
    assert store.slots_df["slot_id"].is_unique


def test_venue_ids_and_inventory_are_independent_of_registration_order():
    now = datetime(2026, 8, 5, 12, tzinfo=CHICAGO)
    first = BookingStore(now_fn=lambda: now)
    second = BookingStore(now_fn=lambda: now)
    places = [
        {"place_id": "place_a", "name": "Same Name", "address": "Address A"},
        {"place_id": "place_b", "name": "Same Name", "address": "Address B"},
    ]
    for place in places:
        first.register_google_place(**place)
    for place in reversed(places):
        second.register_google_place(**place)

    assert {
        v["google_place_id"]: v for v in first.list_venues()
    } == {v["google_place_id"]: v for v in second.list_venues()}
    assert first.slots_df.set_index("slot_id").sort_index().equals(
        second.slots_df.set_index("slot_id").sort_index()
    )


def test_availability_uses_each_venues_local_date():
    now = datetime(2026, 8, 5, 0, tzinfo=CHICAGO)
    store = BookingStore(seed_days=2, now_fn=lambda: now)
    for zone in ["America/Chicago", "America/Los_Angeles", "Asia/Tokyo"]:
        venue = store.register_google_place(
            place_id=zone, name="Test Restaurant", address="Test Address",
            venue_timezone=zone,
        )
        local_date = now.astimezone(ZoneInfo(zone)).date() + timedelta(days=1)
        slots = store.availability(venue["venue_id"], local_date, 4)["slots"]
        local_starts = [s["starts_at"].astimezone(ZoneInfo(zone)) for s in slots]
        assert len(slots) == 4
        assert all(start.date() == local_date for start in local_starts)
        assert [start.strftime("%H:%M") for start in local_starts] == [
            "17:00", "18:30", "20:00", "21:30",
        ]


def test_availability_excludes_past_slots_and_repeat_registration_does_not_reseed():
    clock = [datetime(2026, 8, 5, 20, tzinfo=CHICAGO)]
    store = BookingStore(seed_days=2, now_fn=lambda: clock[0])
    place = {"place_id": "test_place", "name": "Test", "address": "Test Address"}
    venue = store.register_google_place(**place)
    slots = store.availability(venue["venue_id"], clock[0].date(), 4)["slots"]
    assert len(slots) == 1
    assert slots[0]["starts_at"].astimezone(CHICAGO).hour == 21

    clock[0] += timedelta(days=2)
    assert store.register_google_place(**place) == venue
    assert store.state_summary()["slots"] == 8
    assert store.availability(venue["venue_id"], clock[0].date(), 4)["slots"] == []


def test_seed_window_must_not_be_empty():
    with pytest.raises(ValueError, match="seed_days"):
        BookingStore(seed_days=0)


def book(store, venue, slot_date, *, accept=True, key="booking"):
    slot = store.availability(venue["venue_id"], slot_date, 2)["slots"][0]
    hold = store.create_hold(
        slot_id=slot["slot_id"], user_id="user_001", party_size=2,
        idempotency_key=f"{key}-hold",
    )
    return hold, store.confirm_reservation(
        hold_token=hold["hold_token"], user_id="user_001",
        guest_name="Guest", guest_email="guest@example.com", guest_phone=None,
        special_requests=None, idempotency_key=f"{key}-reservation",
        accept_cancellation_policy=accept,
    )


@pytest.mark.parametrize("price_level, has_policy", [
    ("PRICE_LEVEL_EXPENSIVE", True),
    ("PRICE_LEVEL_VERY_EXPENSIVE", True),
    (3, True),
    (4, True),
    ("PRICE_LEVEL_MODERATE", False),
    (2, False),
    ("PRICE_LEVEL_UNSPECIFIED", False),
    (None, False),
])
def test_cancellation_policy_follows_price_level(price_level, has_policy):
    store = BookingStore(seed_days=1)
    venue = store.register_google_place(
        place_id="place", name="Test", address="Test Address",
        price_level=price_level,
    )
    expected = (
        {"fee_cents": 2000, "currency": "USD", "free_cancellation_hours": 24}
        if has_policy else None
    )
    assert venue["cancellation_policy"] == expected
    assert store.get_venue(venue["venue_id"]) == venue
    assert store.list_venues() == [venue]


def test_policy_venue_requires_acceptance_and_keeps_hold():
    now = datetime(2026, 8, 5, 12, tzinfo=CHICAGO)
    store = BookingStore(seed_days=1, now_fn=lambda: now)
    venue = store.register_google_place(
        place_id="place", name="Test", address="Test Address",
        price_level="PRICE_LEVEL_EXPENSIVE",
    )
    with pytest.raises(BookingError) as exc:
        book(store, venue, now.date(), accept=False)
    assert exc.value.status_code == 409
    assert exc.value.code == "cancellation_policy_not_accepted"

    hold = store._records(store.holds_df)[0]
    assert hold["status"] == "held"
    reservation = store.confirm_reservation(
        hold_token=hold["hold_token"], user_id="user_001",
        guest_name="Guest", guest_email="guest@example.com", guest_phone=None,
        special_requests=None, idempotency_key="retry",
        accept_cancellation_policy=True,
    )
    assert reservation["cancellation_policy"]["fee_cents"] == 2000
    assert reservation["free_cancellation_until"] == (
        reservation["starts_at"] - timedelta(hours=24)
    )


def test_late_cancellation_charges_fee_once_and_early_is_free():
    clock = [datetime(2026, 8, 5, 12, tzinfo=CHICAGO)]
    store = BookingStore(seed_days=3, now_fn=lambda: clock[0])
    venue = store.register_google_place(
        place_id="place", name="Test", address="Test Address",
        price_level="PRICE_LEVEL_VERY_EXPENSIVE",
    )
    # The 17:00 slot today is within 24h; the slot two days out is not.
    _, late = book(store, venue, clock[0].date(), key="late")
    _, early = book(
        store, venue, clock[0].date() + timedelta(days=2), key="early"
    )

    cancelled_late = store.cancel_reservation(late["reservation_id"])
    assert cancelled_late["cancellation_fee_charged_cents"] == 2000
    clock[0] += timedelta(hours=1)
    again = store.cancel_reservation(late["reservation_id"])
    assert again["cancellation_fee_charged_cents"] == 2000
    assert again["cancelled_at"] == cancelled_late["cancelled_at"]

    assert store.cancel_reservation(
        early["reservation_id"]
    )["cancellation_fee_charged_cents"] == 0


def test_no_policy_venue_confirms_without_acceptance_and_cancels_free():
    now = datetime(2026, 8, 5, 12, tzinfo=CHICAGO)
    store = BookingStore(seed_days=1, now_fn=lambda: now)
    venue = store.register_google_place(
        place_id="place", name="Test", address="Test Address",
        price_level="PRICE_LEVEL_MODERATE",
    )
    _, reservation = book(store, venue, now.date(), accept=False)
    assert reservation["cancellation_policy"] is None
    assert reservation["free_cancellation_until"] is None
    cancelled = store.cancel_reservation(reservation["reservation_id"])
    assert cancelled["cancellation_fee_charged_cents"] == 0


def test_repeat_registration_backfills_unknown_price_level_only():
    store = BookingStore(seed_days=1)
    place = {"place_id": "place", "name": "Test", "address": "Test Address"}
    unknown = store.register_google_place(**place)
    assert unknown["cancellation_policy"] is None

    backfilled = store.register_google_place(
        **place, price_level="PRICE_LEVEL_EXPENSIVE"
    )
    assert backfilled["price_level"] == "PRICE_LEVEL_EXPENSIVE"
    assert backfilled["cancellation_policy"]["fee_cents"] == 2000

    unchanged = store.register_google_place(
        **place, price_level="PRICE_LEVEL_INEXPENSIVE"
    )
    assert unchanged == backfilled
    assert store.state_summary()["slots"] == 4
