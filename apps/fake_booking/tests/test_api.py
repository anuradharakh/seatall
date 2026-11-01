from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from main import app, store
from app.store import CHICAGO
from tests.conftest import query


client = TestClient(app)

GOOGLE_PLACE = {
    "place_id": "test_google_place_001",
    "name": "Restaurant from search",
    "address": "123 Test Street, Chicago, IL",
    "rating": 4.7,
    "review_count": 230,
    "type": "italian_restaurant",
    "price_level": "PRICE_LEVEL_MODERATE",
    "business_status": "OPERATIONAL",
    "open_now": True,
    "vegetarian": True,
    "dine_in": True,
    "serves_brunch": True,
    "serves_lunch": True,
    "reservable": None,
    "maps_url": "https://maps.google.com/?q=test",
    "lat": 41.9,
    "lng": -87.6,
    "group_match_score": 90,
    "match_reasons": ["Fits the group's budget"],
}


@pytest.fixture(autouse=True)
def reset_store(monkeypatch):
    monkeypatch.setattr(store, "_now_fn", lambda: datetime(2026, 8, 5, 12, tzinfo=CHICAGO))
    monkeypatch.setattr(store, "seed_days", 14)
    store.reset()


def headers(prefix: str) -> dict[str, str]:
    return {"Idempotency-Key": f"{prefix}-{uuid4().hex}"}


def first_slot(party_size: int = 4) -> dict:
    registered = client.post("/v1/demo/venues", json=GOOGLE_PLACE)
    assert registered.status_code == 200
    venue = registered.json()
    response = client.get(
        "/v1/availability",
        params={
            "venue_id": venue["venue_id"],
            "date": query("SELECT min(starts_at AT TIME ZONE 'America/Chicago')::date AS d FROM booking.slots")[0]["d"].isoformat(),
            "party_size": party_size,
        },
    )
    assert response.status_code == 200
    return response.json()["slots"][0]


def test_health_and_empty_inventory():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ok"}

    venues = client.get("/v1/venues")
    assert venues.status_code == 200
    assert venues.json() == []

    state = client.get("/v1/debug/state").json()
    assert state["venues"] == 0
    assert state["slots"] == 0
    assert state["holds_by_status"] == {}


def test_register_normalized_google_result():
    response = client.post("/v1/demo/venues", json=GOOGLE_PLACE)
    assert response.status_code == 200
    venue = response.json()
    assert venue["google_place_id"] == GOOGLE_PLACE["place_id"]
    assert venue["name"] == GOOGLE_PLACE["name"]
    assert venue["address"] == GOOGLE_PLACE["address"]
    assert venue["timezone"] == "America/Chicago"
    assert venue["booking_mode"] == "demo"
    assert client.get(f"/v1/venues/{venue['venue_id']}").json() == venue
    assert client.get("/v1/venues").json() == [venue]
    assert client.get("/v1/debug/state").json()["slots"] == 182


def test_a_place_google_says_serves_neither_brunch_nor_lunch_gets_dinner_only():
    place = {**GOOGLE_PLACE, "place_id": "dinner_only_place", "serves_brunch": False, "serves_lunch": False}
    venue = client.post("/v1/demo/venues", json=place).json()
    slots = client.get("/v1/availability", params={
        "venue_id": venue["venue_id"], "date": "2026-08-06", "party_size": 2}).json()["slots"]
    assert [s["starts_at"][11:16] for s in slots] == ["22:00", "23:30", "01:00", "02:30"]  # 17:00-21:30 Chicago, in UTC
    assert client.get("/v1/debug/state").json()["slots"] == 56


def test_hold_confirm_list_and_cancel_restores_capacity():
    slot = first_slot(party_size=4)
    before = slot["remaining_capacity"]

    hold_response = client.post(
        "/v1/holds",
        headers=headers("hold"),
        json={"slot_id": slot["slot_id"], "user_id": "user_001", "party_size": 4},
    )
    assert hold_response.status_code == 201
    hold = hold_response.json()
    assert hold["status"] == "held"
    assert hold["booking_mode"] == "demo"

    # first_slot registers the same Places result again before querying capacity.
    after_hold = first_slot(party_size=4)
    assert after_hold["remaining_capacity"] == before - 4

    reservation_response = client.post(
        "/v1/reservations",
        headers=headers("reservation"),
        json={
            "hold_token": hold["hold_token"],
            "user_id": "user_001",
            "guest": {
                "name": "Alberto Example",
                "email": "alberto@example.com",
                "phone": "+1-312-555-0101",
            },
            "special_requests": "Vegetarian menu, please.",
        },
    )
    assert reservation_response.status_code == 201
    reservation = reservation_response.json()
    assert reservation["status"] == "confirmed"
    assert reservation["booking_mode"] == "demo"
    assert reservation["venue_name"] == GOOGLE_PLACE["name"]
    assert reservation["confirmation_code"].startswith("SA-")
    assert first_slot()["remaining_capacity"] == before - 4
    state = client.get("/v1/debug/state").json()
    assert state["venues"] == 1
    assert state["slots"] == 182

    listed = client.get(
        "/v1/reservations", params={"user_id": "user_001"}
    ).json()
    assert [item["reservation_id"] for item in listed] == [
        reservation["reservation_id"]
    ]

    cancelled = client.post(
        f"/v1/reservations/{reservation['reservation_id']}/cancel"
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    after_cancel = first_slot(party_size=4)
    assert after_cancel["remaining_capacity"] == before


def test_hold_request_is_idempotent():
    slot = first_slot(party_size=2)
    request_headers = headers("same-hold")
    payload = {"slot_id": slot["slot_id"], "user_id": "user_002", "party_size": 2}

    first = client.post("/v1/holds", headers=request_headers, json=payload)
    second = client.post("/v1/holds", headers=request_headers, json=payload)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["hold_id"] == second.json()["hold_id"]
    assert client.get("/v1/debug/state").json()["holds_by_status"] == {"held": 1}


def test_confirmation_request_is_idempotent():
    slot = first_slot(party_size=2)
    hold = client.post(
        "/v1/holds",
        headers=headers("reservation-hold"),
        json={"slot_id": slot["slot_id"], "user_id": "user_003", "party_size": 2},
    ).json()
    request_headers = headers("same-reservation")
    payload = {
        "hold_token": hold["hold_token"],
        "user_id": "user_003",
        "guest": {"name": "Demo Guest", "email": "demo@example.com"},
    }

    first = client.post("/v1/reservations", headers=request_headers, json=payload)
    second = client.post("/v1/reservations", headers=request_headers, json=payload)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["reservation_id"] == second.json()["reservation_id"]
    assert client.get("/v1/debug/state").json()["reservations_by_status"] == {
        "confirmed": 1
    }


def test_capacity_conflict_returns_409():
    slot = first_slot(party_size=8)
    remaining = slot["remaining_capacity"]

    while remaining:
        party_size = min(8, remaining)
        response = client.post(
            "/v1/holds",
            headers=headers("capacity-fill"),
            json={
                "slot_id": slot["slot_id"],
                "user_id": "user_001",
                "party_size": party_size,
            },
        )
        assert response.status_code == 201
        remaining -= party_size

    second = client.post(
        "/v1/holds",
        headers=headers("capacity-two"),
        json={"slot_id": slot["slot_id"], "user_id": "user_002", "party_size": 2},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "slot_unavailable"


def test_google_place_crosswalk_and_unknown_mapping():
    registered = client.post("/v1/demo/venues", json=GOOGLE_PLACE).json()
    mapped = client.get(f"/v1/venues/by-google-place/{GOOGLE_PLACE['place_id']}")
    assert mapped.status_code == 200
    assert mapped.json() == registered

    missing = client.get("/v1/venues/by-google-place/not-a-demo-place")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "venue_not_bookable"


def test_registration_uses_place_id_and_preserves_original_metadata():
    first = client.post("/v1/demo/venues", json=GOOGLE_PLACE).json()
    repeated = client.post(
        "/v1/demo/venues",
        json={**GOOGLE_PLACE, "name": "Changed name", "timezone": "Asia/Tokyo"},
    ).json()
    assert repeated == first

    other = client.post(
        "/v1/demo/venues", json={**GOOGLE_PLACE, "place_id": "test_google_place_002"}
    ).json()
    assert other["venue_id"] != first["venue_id"]
    state = client.get("/v1/debug/state").json()
    assert state["venues"] == 2
    assert state["slots"] == 364


@pytest.mark.parametrize("changes", [
    {"place_id": "   "}, {"name": ""}, {"address": None},
    {"timezone": "Not/A_Timezone"}, {"timezone": "../Chicago"},
])
def test_invalid_registration_does_not_create_inventory(changes):
    response = client.post("/v1/demo/venues", json={**GOOGLE_PLACE, **changes})
    assert response.status_code == 422
    assert client.get("/v1/debug/state").json()["venues"] == 0


def test_expensive_venue_policy_acceptance_and_late_cancellation_fee():
    place = {
        **GOOGLE_PLACE,
        "place_id": "expensive_place",
        "price_level": "PRICE_LEVEL_EXPENSIVE",
    }
    venue = client.post("/v1/demo/venues", json=place).json()
    policy = {"fee_cents": 2000, "currency": "USD", "free_cancellation_hours": 24}
    assert venue["cancellation_policy"] == policy

    availability = client.get(
        "/v1/availability",
        params={"venue_id": venue["venue_id"], "date": "2026-08-05", "party_size": 2},
    ).json()
    assert availability["venue"]["cancellation_policy"] == policy

    hold = client.post(
        "/v1/holds",
        headers=headers("policy-hold"),
        json={
            "slot_id": availability["slots"][0]["slot_id"],
            "user_id": "user_001",
            "party_size": 2,
        },
    ).json()
    payload = {
        "hold_token": hold["hold_token"],
        "user_id": "user_001",
        "guest": {"name": "Demo Guest", "email": "demo@example.com"},
    }
    rejected = client.post(
        "/v1/reservations", headers=headers("policy-reject"), json=payload
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "cancellation_policy_not_accepted"

    accepted = client.post(
        "/v1/reservations",
        headers=headers("policy-accept"),
        json={**payload, "accept_cancellation_policy": True},
    )
    assert accepted.status_code == 201
    reservation = accepted.json()
    assert reservation["cancellation_policy"] == policy
    assert reservation["cancellation_fee_charged_cents"] == 0

    cancelled = client.post(
        f"/v1/reservations/{reservation['reservation_id']}/cancel"
    ).json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancellation_fee_charged_cents"] == 2000


@pytest.mark.parametrize("price_level", [5, -1])
def test_out_of_range_numeric_price_level_is_rejected(price_level):
    response = client.post(
        "/v1/demo/venues", json={**GOOGLE_PLACE, "price_level": price_level}
    )
    assert response.status_code == 422


def test_reset_clears_registered_inventory_and_bookings():
    slot = first_slot()
    client.post(
        "/v1/holds", headers=headers("reset"),
        json={"slot_id": slot["slot_id"], "user_id": "user_001", "party_size": 4},
    )
    response = client.post("/v1/debug/reset")
    assert response.status_code == 200
    assert response.json() == {
        "venues": 0, "slots": 0, "open_slots": 0,
        "holds_by_status": {}, "reservations_by_status": {},
    }
    assert client.get("/v1/venues").json() == []
    assert first_slot()["remaining_capacity"] == slot["remaining_capacity"]


def test_not_ready_when_the_database_is_unreachable(monkeypatch):
    from sqlalchemy import create_engine

    monkeypatch.setattr(store, "_engine", create_engine("postgresql+psycopg://nobody:x@127.0.0.1:1/none"))
    assert client.get("/health").json() == {"status": "ok"}  # alive, even if not ready
    response = client.get("/health/ready")
    assert response.status_code == 503 and response.json() == {"status": "unavailable"}
