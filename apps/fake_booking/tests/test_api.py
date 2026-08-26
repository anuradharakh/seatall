from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from main import app, store


client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_store():
    store.reset()


def headers(prefix: str) -> dict[str, str]:
    return {"Idempotency-Key": f"{prefix}-{uuid4().hex}"}


def first_slot(party_size: int = 4) -> dict:
    venues = client.get("/v1/venues").json()
    venue = venues[0]
    response = client.get(
        "/v1/availability",
        params={
            "venue_id": venue["venue_id"],
            "date": store.slots_df["starts_at"].min().date().isoformat(),
            "party_size": party_size,
        },
    )
    assert response.status_code == 200
    return response.json()["slots"][0]


def test_health_and_seeded_inventory():
    assert client.get("/health").json() == {"status": "ok"}

    venues = client.get("/v1/venues")
    assert venues.status_code == 200
    assert len(venues.json()) == 5

    state = client.get("/v1/debug/state").json()
    assert state["venues"] == 5
    assert state["slots"] == 280
    assert state["holds_by_status"] == {}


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
    assert reservation["confirmation_code"].startswith("SA-")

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
    mapped = client.get("/v1/venues/by-google-place/demo_google_mizu_house")
    assert mapped.status_code == 200
    assert mapped.json()["venue_id"] == "venue_mizu_house"

    missing = client.get("/v1/venues/by-google-place/not-a-demo-place")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "venue_not_bookable"
