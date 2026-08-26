from datetime import datetime, timedelta

from app.store import BookingStore, CHICAGO


def test_expired_hold_restores_capacity():
    clock = [datetime(2026, 8, 5, 12, 0, tzinfo=CHICAGO)]
    store = BookingStore(hold_minutes=5, seed_days=2, now_fn=lambda: clock[0])

    venue = store.list_venues()[0]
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

