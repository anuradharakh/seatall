import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from main import app, build_runtime, get_runtime


TIDY = "Here are events Alberto saved on Instagram:\n1. AI Builders Night at West Loop Innovation Hub - Oct 15, 6:30 PM https://www.instagram.com/p/abc/"


@pytest.fixture
def runtime(tmp_path):
    return build_runtime(Settings(data_dir=tmp_path))


@pytest.fixture
def client(runtime):
    app.dependency_overrides[get_runtime] = lambda: runtime
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def token(runtime):
    return runtime.tokens["user_001"]


def test_plain_text_with_token_in_url(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", content=TIDY, headers={"Content-Type": "text/plain"})

    assert response.status_code == 200
    assert response.json()["saved_titles"] == ["AI Builders Night"]
    [event] = runtime.store.events_for("user_001")
    assert (event["venue"], event["source_platform"]) == ("West Loop Innovation Hub", "instagram")
    [delivery] = runtime.store.deliveries_for("user_001")
    assert delivery["raw_body"] == TIDY and delivery["format"] == "text"


def test_json_text_field_with_bearer_token(client, runtime, token):
    response = client.post("/v1/inbox", json={"data": {"message": TIDY}}, headers={"Authorization": f"Bearer {token}"})
    assert response.json()["events_saved"] == 1
    assert runtime.store.deliveries_for("user_001")[-1]["format"] == "json_text"


def test_structured_events(client, runtime, token):
    body = {"events": [
        {"title": "DJ set", "category": "music", "starts_at": "2026-10-17T23:00:00", "venue": "Smartbar"},
        {"title": "x", "category": "not-a-category"},
    ]}
    response = client.post(f"/v1/inbox/{token}", json=body).json()

    assert (response["events_saved"], response["invalid_events"]) == (1, 1)
    [event] = runtime.store.events_for("user_001")
    assert event["starts_at"] == "2026-10-17T23:00:00-05:00"  # naive times get the local zone


def test_unknown_json_shape_falls_back_to_all_strings(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", json={"a": [{"b": "jazz night @ Green Mill Oct 16, 9 PM"}]}).json()
    assert response["saved_titles"] == ["Jazz night"]


def test_no_events_is_still_kept(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", content="hello from muse").json()
    assert response["events_saved"] == 0
    assert runtime.store.deliveries_for("user_001")[-1]["raw_body"] == "hello from muse"


def test_duplicates_are_skipped(client, runtime, token):
    client.post(f"/v1/inbox/{token}", content=TIDY)
    response = client.post(f"/v1/inbox/{token}", content=TIDY).json()
    assert (response["events_saved"], response["duplicates_skipped"]) == (0, 1)


@pytest.mark.parametrize("call", [
    lambda c: c.post("/v1/inbox/not-a-real-token", content=TIDY),
    lambda c: c.post("/v1/inbox", content=TIDY),
    lambda c: c.post("/v1/inbox", content=TIDY, headers={"Authorization": "Bearer wrong"}),
    lambda c: c.get("/v1/inbox/not-a-real-token/events"),
])
def test_bad_tokens_are_rejected_and_bodies_not_kept(client, runtime, call):
    assert call(client).status_code == 401
    stored = json.loads(runtime.settings.store_path.read_text()) if runtime.settings.store_path.exists() else {}
    assert "AI Builders" not in json.dumps(stored)


def test_each_token_only_sees_its_own_user(client, runtime):
    client.post(f"/v1/inbox/{runtime.tokens['user_001']}", content=TIDY)
    other = client.get(f"/v1/inbox/{runtime.tokens['user_002']}/events").json()
    assert other == {"user_id": "user_002", "events": []}


def test_empty_and_oversized_bodies(client, token, runtime):
    assert client.post(f"/v1/inbox/{token}", content="  ").status_code == 400
    big = "x" * (runtime.settings.max_body_bytes + 1)
    assert client.post(f"/v1/inbox/{token}", content=big).status_code == 413


def test_docs_are_not_public(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
