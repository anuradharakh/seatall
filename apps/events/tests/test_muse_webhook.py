import logging
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.sources.muse.settings import SENDER, Settings, load_settings
from app.sources.muse import store
from webhook.main import app, build_runtime, get_runtime


TIDY = "Here are events Alberto saved on Instagram:\n1. AI Builders Night at West Loop Innovation Hub - Oct 15, 6:30 PM https://www.instagram.com/p/abc/"
TOKEN = secrets.token_urlsafe(32)
FAR = {"title": "DJ set", "category": "music", "starts_at": "2035-10-17T23:00:00", "venue": "Smartbar",
       "source_url": "https://www.instagram.com/p/dj/", "source_platform": "instagram"}


@pytest.fixture
def runtime(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.muse_deliveries, events.ingest_runs CASCADE"))
        c.execute(text("TRUNCATE events.muse_events"))
    yield build_runtime(Settings(token=TOKEN), events_db)
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.muse_deliveries, events.ingest_runs CASCADE"))
        c.execute(text("TRUNCATE events.muse_events"))


@pytest.fixture
def client(runtime):
    app.dependency_overrides[get_runtime] = lambda: runtime
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def token():
    return TOKEN


def test_plain_text_with_token_in_url(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", content=TIDY, headers={"Content-Type": "text/plain"})

    assert response.status_code == 200
    assert response.json()["saved_titles"] == ["AI Builders Night"]
    [event] = store.events_for(runtime.engine, SENDER)
    assert (event["venue"], event["source_platform"]) == ("West Loop Innovation Hub", "instagram")
    [delivery] = store.deliveries_for(runtime.engine, SENDER)
    assert delivery["raw_body"] == TIDY and delivery["format"] == "text"


def test_json_text_field_with_bearer_token(client, runtime, token):
    response = client.post("/v1/inbox", json={"data": {"message": TIDY}}, headers={"Authorization": f"Bearer {token}"})
    assert response.json()["events_saved"] == 1
    assert store.deliveries_for(runtime.engine, SENDER)[-1]["format"] == "json_text"


def test_structured_events(client, runtime, token):
    body = {"events": [{**FAR, "starts_at": "2026-10-17T23:00:00"}, {"title": "x", "category": "not-a-category"}]}
    response = client.post(f"/v1/inbox/{token}", json=body).json()

    assert (response["events_saved"], response["invalid_events"]) == (1, 1)
    [event] = store.events_for(runtime.engine, SENDER)
    assert event["start_at"].isoformat() == "2026-10-18T04:00:00+00:00"  # naive times get the local zone (23:00 Chicago, shown in UTC)


def test_unknown_json_shape_falls_back_to_all_strings(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", json={"a": [{"b": "jazz night @ Green Mill Oct 16, 9 PM"}]}).json()
    assert response["saved_titles"] == ["Jazz night"]


def test_no_events_is_still_kept(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", content="hello from muse").json()
    assert response["events_saved"] == 0
    assert store.deliveries_for(runtime.engine, SENDER)[-1]["raw_body"] == "hello from muse"


def test_duplicates_are_skipped(client, token):
    client.post(f"/v1/inbox/{token}", content=TIDY)
    response = client.post(f"/v1/inbox/{token}", content=TIDY).json()
    assert (response["events_saved"], response["duplicates_skipped"]) == (0, 1)


@pytest.mark.parametrize("call", [
    lambda c: c.post("/v1/inbox/not-a-real-token", content=TIDY),
    lambda c: c.post("/v1/inbox", content=TIDY),
    lambda c: c.post("/v1/inbox", content=TIDY, headers={"Authorization": "Bearer wrong"}),
    lambda c: c.post("/v1/inbox", content=TIDY, headers={"Authorization": f"Basic {TOKEN}"}),
    lambda c: c.post(f"/v1/inbox/{TOKEN[:-1]}", content=TIDY),
    lambda c: c.get("/v1/inbox/not-a-real-token/events"),
    lambda c: c.get("/v1/inbox/not-a-real-token/deliveries"),
])
def test_bad_tokens_are_rejected_and_bodies_not_kept(client, runtime, call):
    assert call(client).status_code == 401
    with runtime.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_deliveries WHERE raw_body IS NOT NULL")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 0


def test_every_delivery_is_stored_under_the_one_sender(client, runtime, token):
    client.post(f"/v1/inbox/{token}", content=TIDY)
    client.post("/v1/inbox", json={"events": [FAR]}, headers={"Authorization": f"Bearer {token}"})

    with runtime.engine.connect() as c:
        senders = {r[0] for r in c.execute(text("SELECT user_ref FROM events.muse_events UNION SELECT user_ref FROM events.muse_deliveries"))}
    assert senders == {SENDER}
    assert [e["title"] for e in client.get(f"/v1/inbox/{token}/events").json()["events"]] == ["AI Builders Night", "DJ set"]
    assert len(client.get(f"/v1/inbox/{token}/deliveries").json()["deliveries"]) == 2


@pytest.mark.parametrize("configured", [None, "", "too-short-" * 3])
def test_without_a_long_enough_token_every_call_is_refused(events_db, configured):
    app.dependency_overrides[get_runtime] = lambda: build_runtime(Settings(token=configured), events_db)
    try:
        client, sent = TestClient(app), configured or "anything"
        for response in (client.post(f"/v1/inbox/{sent}", content=TIDY), client.post("/v1/inbox", content=TIDY),
                         client.post("/v1/inbox", content=TIDY, headers={"Authorization": f"Bearer {sent}"}),
                         client.get(f"/v1/inbox/{sent}/events")):
            assert response.status_code == 503 and response.json()["error"]["code"] == "not_configured"
    finally:
        app.dependency_overrides.clear()
    with events_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM events.muse_deliveries WHERE raw_body IS NOT NULL")).scalar_one() == 0


def test_the_token_comes_from_the_environment_and_a_short_one_is_flagged(monkeypatch, caplog):
    monkeypatch.setenv("EVENTS_SECRETS", "env")
    monkeypatch.setenv("MUSE_WEBHOOK_TOKEN", TOKEN)
    assert load_settings().accepts(TOKEN)

    monkeypatch.setenv("MUSE_WEBHOOK_TOKEN", "tiny-secret")
    with caplog.at_level(logging.ERROR, logger="muse_webhook"):
        settings = load_settings()
    assert not settings.configured and not settings.accepts("tiny-secret")
    assert "shorter than 32" in caplog.text and "tiny-secret" not in caplog.text                     # the value is never logged

    monkeypatch.delenv("MUSE_WEBHOOK_TOKEN")
    assert load_settings().token is None


def test_the_per_user_token_table_is_gone(events_db):
    with events_db.connect() as c:
        assert c.execute(text("SELECT to_regclass('events.muse_tokens')")).scalar_one() is None


def test_empty_and_oversized_bodies(client, token, runtime):
    assert client.post(f"/v1/inbox/{token}", content="  ").status_code == 400
    big = "x" * (runtime.settings.max_body_bytes + 1)
    assert client.post(f"/v1/inbox/{token}", content=big).status_code == 413
    with runtime.engine.connect() as c:
        reasons = sorted(r[0] for r in c.execute(text("SELECT reason FROM events.muse_deliveries WHERE outcome = 'rejected'")))
    assert reasons == ["empty", "too_large"]


def test_docs_are_not_public(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_delivery_is_compiled_into_seatall_events_as_corroborated(client, runtime, token):
    client.post(f"/v1/inbox/{token}", json={"events": [FAR]})

    with runtime.engine.connect() as c:
        [row] = c.execute(text("SELECT title, confidence, sources FROM events.seatall_events")).all()
        linked = c.execute(text("SELECT count(*) FROM events.muse_events WHERE seatall_event_id IS NOT NULL")).scalar_one()
    assert (row.title, row.confidence, row.sources) == ("DJ set", "corroborated", ["muse"])
    assert linked == 1


def test_an_old_per_user_row_and_a_new_one_make_one_compiled_event(client, runtime, token):
    store.save_delivery(runtime.engine, "user_001", {"format": "structured"}, [FAR])           # a row from before the one sender
    client.post(f"/v1/inbox/{token}", json={"events": [FAR]})

    with runtime.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 2
        assert c.execute(text("SELECT count(*) FROM events.seatall_events")).scalar_one() == 1


def test_event_without_a_link_is_landed_but_not_compiled(client, runtime, token):
    client.post(f"/v1/inbox/{token}", json={"events": [{k: v for k, v in FAR.items() if k != "source_url"}]})

    with runtime.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 1
        assert c.execute(text("SELECT count(*) FROM events.seatall_events")).scalar_one() == 0


# --- format v1 (M3): the fields seatall_events has, Muse's own id ---------------------------------------

FULL = {"id": "muse-123", "title": "Jazz at the Green Mill", "category": "music",
        "starts_at": "2035-11-14T19:30:00-06:00", "ends_at": "2035-11-14T22:00:00", "venue": "Green Mill",
        "address": "4802 N Broadway, Chicago, IL", "neighborhood": "Uptown", "lat": 41.969, "lng": -87.6597,
        "price_text": "$15 cover", "is_free": False, "source_url": "https://www.instagram.com/p/jazz/",
        "image_url": "https://images.example/jazz.jpg", "summary": "Late-night jazz in a 1907 bar.", "source_platform": "instagram"}


def test_a_full_v1_event_lands_with_every_field(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", json={"version": 1, "events": [FULL]}).json()

    assert (response["events_saved"], response["invalid_events"]) == (1, 0)
    [event] = store.events_for(runtime.engine, SENDER)
    raw = event["raw"]
    assert {k: raw[k] for k in FULL if k not in ("ends_at",)} == {k: v for k, v in FULL.items() if k != "ends_at"}
    assert raw["ends_at"] == "2035-11-14T22:00:00-06:00"                     # no offset = Chicago time, like starts_at
    assert (event["venue"], event["source_platform"]) == ("Green Mill", "instagram")


@pytest.mark.parametrize("bad, field", [
    ({"venu": "Green Mill"}, "venu"),                                          # a misspelled field
    ({"category": "concerts"}, "category"),                                    # not one of ours
    ({"lng": None}, ""),                                                       # lat without lng
    ({"image_url": "ftp://images.example/x.jpg"}, "image_url"),
    ({"ends_at": "not a time"}, "ends_at"),
])
def test_a_bad_field_is_refused_and_named_in_the_reply(client, runtime, token, bad, field):
    response = client.post(f"/v1/inbox/{token}", json={"events": [{**FULL, **bad}, FAR]}).json()

    assert (response["events_saved"], response["invalid_events"]) == (1, 1)
    [detail] = response["invalid_details"]
    assert detail["index"] == 0 and [e["field"] for e in detail["errors"]] == [field]
    assert all("Green Mill" not in e["message"] for e in detail["errors"])      # messages name the rule, not the value


def test_an_unlisted_platform_becomes_other(client, runtime, token):
    client.post(f"/v1/inbox/{token}", json={"events": [{**FULL, "source_platform": "TikTok"}]})
    assert store.events_for(runtime.engine, SENDER)[0]["source_platform"] == "other"


def test_the_old_tech_and_ai_categories_are_still_accepted(client, token):
    response = client.post(f"/v1/inbox/{token}", json={"events": [{**FAR, "category": "tech"}, {**FULL, "category": "ai"}]}).json()
    assert response["events_saved"] == 2


def test_a_resend_with_the_same_id_updates_the_row_instead_of_adding_one(client, runtime, token):
    client.post(f"/v1/inbox/{token}", json={"events": [FULL]})
    response = client.post(f"/v1/inbox/{token}", json={"events": [{**FULL, "title": "Jazz at the Green Mill (late set)",
                                                                   "starts_at": "2035-11-14T21:00:00-06:00"}]}).json()

    assert (response["events_saved"], response["events_updated"], response["duplicates_skipped"]) == (0, 1, 0)
    [event] = store.events_for(runtime.engine, SENDER)
    assert event["title"] == "Jazz at the Green Mill (late set)" and event["start_at"].isoformat() == "2035-11-15T03:00:00+00:00"
    assert store.deliveries_for(runtime.engine, SENDER)[-1]["event_ids"] == [event["event_id"]]


def test_the_same_id_twice_in_one_delivery_counts_once(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", json={"events": [FULL, {**FULL, "title": "Another title"}]}).json()
    assert (response["events_saved"], response["duplicates_skipped"]) == (1, 1)
    assert [e["title"] for e in store.events_for(runtime.engine, SENDER)] == ["Jazz at the Green Mill"]
