"""The service is private: it needs its credential, hides debug tools in prod, logs no personal data."""

import logging
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import main
from app.store import CHICAGO
from tests.conftest import query

client = TestClient(main.app)
PLACE = {"place_id": "hard-1", "name": "Hardening Test", "address": "1 Main St"}


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("BOOKING_API_KEY", "s3cret-key")
    return {"X-Service-Key": "s3cret-key"}


def test_every_call_needs_the_service_key(key):
    for headers in ({}, {"X-Service-Key": "wrong"}, {"X-Service-Key": "s3cret-key "}):
        r = client.get("/v1/venues", headers=headers)
        assert r.status_code == 401
        assert r.json() == {"error": {"code": "unauthorized", "message": "A valid service key is required."}}
    assert client.post("/v1/demo/venues", json=PLACE).status_code == 401
    assert query("SELECT count(*) AS n FROM booking.venues") == [{"n": 0}]   # a refused call changed nothing

    assert client.get("/v1/venues", headers=key).status_code == 200
    assert client.post("/v1/demo/venues", json=PLACE, headers=key).status_code == 200


def test_probes_need_no_key(key):
    assert client.get("/health").status_code == 200
    assert client.get("/health/ready").status_code == 200


def test_no_key_is_allowed_only_for_local_development(monkeypatch):
    monkeypatch.delenv("BOOKING_API_KEY", raising=False)
    assert client.get("/v1/venues").status_code == 200   # local: open for convenience
    for env in ("demo", "prod"):
        monkeypatch.setenv("BOOKING_ENV", env)
        with pytest.raises(RuntimeError, match="BOOKING_API_KEY"):
            main.check_settings()
    monkeypatch.setenv("BOOKING_API_KEY", "k")
    main.check_settings()   # fine once the key is set


def test_debug_tools_are_off_in_prod(monkeypatch, key):
    monkeypatch.setenv("BOOKING_ENV", "prod")
    client.post("/v1/demo/venues", json=PLACE, headers=key)
    for method, path in (("get", "/v1/debug/state"), ("post", "/v1/debug/reset")):
        r = getattr(client, method)(path, headers=key)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert query("SELECT count(*) AS n FROM booking.venues") == [{"n": 1}]   # the reset did not run

    monkeypatch.setenv("BOOKING_ENV", "demo")
    assert client.get("/v1/debug/state", headers=key).status_code == 200


def test_browsers_get_no_cors_access_by_default():
    r = client.options("/v1/venues", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers


def test_requests_are_logged_with_an_id_and_without_personal_data(caplog):
    with caplog.at_level(logging.INFO, logger="booking"):
        r = client.get("/v1/reservations", params={"user_id": "alice@example.com"}, headers={"X-Request-Id": "req-123"})
    assert r.headers["X-Request-Id"] == "req-123"
    text = " ".join(rec.getMessage() for rec in caplog.records)
    assert "GET /v1/reservations 200" in text and "req-123" in text
    assert "alice" not in text
    assert client.get("/health").headers["X-Request-Id"]   # generated when the caller sends none


def test_expiry_sweep_endpoint_gives_capacity_back_once(monkeypatch, key):
    clock = [datetime(2026, 8, 5, 12, tzinfo=CHICAGO)]
    monkeypatch.setattr(main.store, "_now_fn", lambda: clock[0])
    venue = client.post("/v1/demo/venues", json=PLACE, headers=key).json()
    slot = client.get("/v1/availability", headers=key, params={
        "venue_id": venue["venue_id"], "date": "2026-08-05", "party_size": 2}).json()["slots"][0]
    held = client.post("/v1/holds", headers={**key, "Idempotency-Key": "sweep"},
                       json={"slot_id": slot["slot_id"], "user_id": "u", "party_size": 2})
    assert held.status_code == 201

    assert client.post("/v1/internal/expire-holds", headers=key).json() == {"expired": 0}   # not overdue yet
    clock[0] += timedelta(minutes=6)
    assert client.post("/v1/internal/expire-holds", headers=key).json() == {"expired": 1}
    assert client.post("/v1/internal/expire-holds", headers=key).json() == {"expired": 0}   # second call: nothing left
    assert query("SELECT remaining_capacity, total_capacity FROM booking.slots WHERE slot_id = :s",
                 s=slot["slot_id"]) == [{"remaining_capacity": 12, "total_capacity": 12}]
    assert client.post("/v1/internal/expire-holds").status_code == 401   # the sweep needs the key like any call
