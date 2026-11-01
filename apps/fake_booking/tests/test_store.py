from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.errors import BookingError
from app.store import BookingStore, CHICAGO, FALLBACK_SHARE, seatings
from tests.conftest import query

# A venue that serves brunch, lunch and dinner: all nine service times.
ALL_MEALS = {"serves_brunch": True, "serves_lunch": True}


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
            place_id="same_place", name="Test Restaurant", address="Test Address", **ALL_MEALS,
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        venues = list(executor.map(register, range(12)))

    assert len({venue["venue_id"] for venue in venues}) == 1
    assert store.state_summary()["venues"] == 1
    assert store.state_summary()["slots"] == 26
    assert len(query("SELECT DISTINCT slot_id FROM booking.slots")) == 26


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
    first_venues = {v["google_place_id"]: v for v in first.list_venues()}
    first_slots = query("SELECT * FROM booking.slots ORDER BY slot_id")

    second.reset()
    for place in reversed(places):
        second.register_google_place(**place)

    assert first_venues == {v["google_place_id"]: v for v in second.list_venues()}
    assert first_slots == query("SELECT * FROM booking.slots ORDER BY slot_id")


def test_availability_uses_each_venues_local_date():
    now = datetime(2026, 8, 5, 0, tzinfo=CHICAGO)
    store = BookingStore(seed_days=2, now_fn=lambda: now)
    for zone in ["America/Chicago", "America/Los_Angeles", "Asia/Tokyo"]:
        venue = store.register_google_place(
            place_id=zone, name="Test Restaurant", address="Test Address",
            venue_timezone=zone, **ALL_MEALS,
        )
        local_date = now.astimezone(ZoneInfo(zone)).date() + timedelta(days=1)
        slots = store.availability(venue["venue_id"], local_date, 4)["slots"]
        local_starts = [s["starts_at"].astimezone(ZoneInfo(zone)) for s in slots]
        assert len(slots) == 13
        assert all(start.date() == local_date for start in local_starts)
        assert [start.strftime("%H:%M") for start in local_starts] == [
            "10:00", "11:00", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00",
            "17:00", "18:30", "20:00", "21:30",
        ]


def test_availability_excludes_past_slots_and_repeat_registration_keeps_bookings():
    clock = [datetime(2026, 8, 5, 20, tzinfo=CHICAGO)]
    store = BookingStore(seed_days=2, now_fn=lambda: clock[0])
    place = {"place_id": "test_place", "name": "Test", "address": "Test Address", **ALL_MEALS}
    venue = store.register_google_place(**place)
    slots = store.availability(venue["venue_id"], clock[0].date(), 4)["slots"]
    assert len(slots) == 1
    assert slots[0]["starts_at"].astimezone(CHICAGO).hour == 21
    hold = store.create_hold(
        slot_id=slots[0]["slot_id"], user_id="user_001", party_size=4, idempotency_key="keep-me",
    )

    # Two days later registration tops the window up with the missing days (decision D2);
    # it changes nothing already stored.
    clock[0] = datetime(2026, 8, 7, 12, tzinfo=CHICAGO)
    assert store.register_google_place(**place) == venue
    assert store.state_summary()["slots"] == 52
    assert len(store.availability(venue["venue_id"], clock[0].date(), 4)["slots"]) == 10  # 12:30 onward
    assert store.get_hold(hold["hold_id"])["status"] == "expired"
    old_slot = query("SELECT remaining_capacity, total_capacity FROM booking.slots WHERE slot_id = :s",
                     s=slots[0]["slot_id"])[0]
    assert old_slot["remaining_capacity"] == old_slot["total_capacity"]  # the hold lapsed, capacity is back


def test_repeat_registration_within_the_window_adds_nothing():
    store = BookingStore(seed_days=3)
    place = {"place_id": "test_place", "name": "Test", "address": "Test Address", **ALL_MEALS}
    store.register_google_place(**place)
    store.register_google_place(**place)
    assert store.state_summary()["slots"] == 39


BRUNCH = ["10:00", "11:00"]
LUNCH = ["12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00"]
DINNER = ["17:00", "18:30", "20:00", "21:30"]


def local_starts(store, venue, day):
    return [s["starts_at"].astimezone(CHICAGO).strftime("%H:%M")
            for s in store.availability(venue["venue_id"], day, 2)["slots"]]


@pytest.mark.parametrize("brunch, lunch, expected", [
    (True, True, BRUNCH + LUNCH + DINNER),
    (True, False, BRUNCH + DINNER),
    (False, True, LUNCH + DINNER),
    (False, False, DINNER),
])
def test_service_times_follow_what_google_says(brunch, lunch, expected):
    now = datetime(2026, 8, 5, 8, tzinfo=CHICAGO)
    store = BookingStore(seed_days=1, now_fn=lambda: now)
    venue = store.register_google_place(place_id="place", name="Test", address="Test Address",
                                        serves_brunch=brunch, serves_lunch=lunch)
    assert local_starts(store, venue, now.date()) == expected


def test_when_google_doesnt_say_a_fixed_share_of_venues_get_brunch_and_lunch():
    ids = [f"place_{i}" for i in range(2000)]
    picked = {pid: [t.strftime("%H:%M") for t, _, _ in seatings(pid)] for pid in ids}
    assert all(set(DINNER) <= set(times) for times in picked.values())
    for meal, times in (("brunch", BRUNCH), ("lunch", LUNCH)):
        share = 100 * sum(set(times) <= set(t) for t in picked.values()) / len(ids)
        assert abs(share - FALLBACK_SHARE[meal]) < 4
        # a meal comes with all of its times or none of them
        assert all(set(times) <= set(t) or not set(times) & set(t) for t in picked.values())
    assert picked == {pid: [t.strftime("%H:%M") for t, _, _ in seatings(pid)] for pid in ids}  # same answer every time
    # what Google says always wins over the fallback
    assert [t.strftime("%H:%M") for t, _, _ in seatings("place_0", False, False)] == DINNER


def test_service_times_are_picked_once_when_the_venue_is_created():
    now = datetime(2026, 8, 5, 8, tzinfo=CHICAGO)
    store = BookingStore(seed_days=2, now_fn=lambda: now)
    place = {"place_id": "place", "name": "Test", "address": "Test Address"}
    venue = store.register_google_place(**place, serves_brunch=False, serves_lunch=False)
    hold = store.create_hold(slot_id=store.availability(venue["venue_id"], now.date(), 4)["slots"][0]["slot_id"],
                             user_id="user_001", party_size=4, idempotency_key="keep")
    # A later registration that says otherwise (or nothing) keeps the venue's times and its hold.
    store.register_google_place(**place, serves_brunch=True, serves_lunch=True)
    store.register_google_place(**place)
    assert local_starts(store, venue, now.date()) == DINNER
    assert store.state_summary()["slots"] == 8
    assert store.get_hold(hold["hold_id"])["status"] == "held"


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

    hold = query("SELECT hold_token, status FROM booking.holds")[0]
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
    # The first open slot today is within 24h; the slot two days out is not.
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
    place = {"place_id": "place", "name": "Test", "address": "Test Address", **ALL_MEALS}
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
    assert store.state_summary()["slots"] == 13
