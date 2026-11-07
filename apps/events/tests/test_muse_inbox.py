"""The webhook in gcs mode (MUSE_INBOX=gcs): deliveries become files in a bucket, no database (MUSE_HOSTING_PLAN.md, G2).
A fake storage client stands in for Cloud Storage; no test here has a database."""

import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.sources.muse import inbox
from app.sources.muse.settings import Settings, load_settings
from webhook import main
from webhook.main import app, build_runtime, get_runtime

TOKEN = secrets.token_urlsafe(32)
GOOD = {"id": "muse-1", "title": "Jazz at the Green Mill", "category": "music", "starts_at": "2035-11-14T19:30:00",
        "venue": "Green Mill", "source_url": "https://www.greenmilljazz.com/"}


class Conflict(Exception):
    pass


class FakeStorage:
    """The few calls GcsInbox makes on google.cloud.storage."""

    def __init__(self, fail: bool = False):
        self.files: dict[str, str] = {}
        self.content_types: dict[str, str] = {}
        self.fail = fail
        self.bucket_name = None

    def bucket(self, name):
        self.bucket_name = name
        return self

    def blob(self, name):
        return FakeBlob(self, name)


class FakeBlob:
    def __init__(self, storage: FakeStorage, name: str):
        self.storage, self.name = storage, name

    def upload_from_string(self, data, content_type=None, if_generation_match=None):
        if self.storage.fail:
            raise RuntimeError("bucket unavailable")
        if if_generation_match == 0 and self.name in self.storage.files:
            raise Conflict(self.name)
        self.storage.files[self.name] = data
        self.storage.content_types[self.name] = content_type


def queued_client(storage: FakeStorage, token: str | None = TOKEN) -> TestClient:
    runtime = build_runtime(Settings(token=token, inbox="gcs", bucket="muse-inbox"), bucket=inbox.GcsInbox("muse-inbox", client=storage))
    app.dependency_overrides[get_runtime] = lambda: runtime
    return TestClient(app)


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("gcs mode must never create a database engine")
    monkeypatch.setattr(main, "get_engine", refuse)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def client(storage):
    return queued_client(storage)


def test_a_delivery_is_saved_as_one_file_and_answered_202(client, storage):
    body = json.dumps({"version": 1, "events": [GOOD, {**GOOD, "id": "muse-2", "venu": "typo"}]})
    before = datetime.now(timezone.utc)
    response = client.post(f"/v1/inbox/{TOKEN}", content=body, headers={"Content-Type": "application/json", "User-Agent": "Muse"})

    assert response.status_code == 202
    reply = response.json()
    assert (reply["status"], reply["events_queued"], reply["invalid_events"]) == ("queued", 1, 1)
    assert reply["queued_titles"] == ["Jazz at the Green Mill"]
    assert reply["invalid_details"][0]["errors"][0]["field"] == "venu"                    # Muse still learns about bad fields
    assert re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{8}", reply["delivery_id"])

    [(name, saved)] = storage.files.items()
    assert storage.bucket_name == "muse-inbox" and name == f"muse/inbox/{reply['delivery_id']}.json"
    assert storage.content_types[name] == "application/json"
    kept = json.loads(saved)
    assert kept["raw_body"] == body                                                         # the whole body, invalid item too
    assert (kept["content_type"], kept["user_agent"]) == ("application/json", "Muse")
    assert before - timedelta(seconds=1) <= datetime.fromisoformat(kept["received_at"]) <= datetime.now(timezone.utc)


def test_the_bearer_route_queues_too(client, storage):
    response = client.post("/v1/inbox", json={"version": 1, "events": [GOOD]}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 202 and len(storage.files) == 1


def test_a_body_with_no_events_is_still_kept(client, storage):
    reply = client.post(f"/v1/inbox/{TOKEN}", content="hello from muse").json()
    assert reply["events_queued"] == 0 and "no events were found" in reply["message"]
    assert json.loads(next(iter(storage.files.values())))["raw_body"] == "hello from muse"


@pytest.mark.parametrize("call", [
    lambda c: c.post("/v1/inbox/wrong-token-wrong-token-wrong-token-wrong", content="secret post"),
    lambda c: c.post(f"/v1/inbox/{TOKEN[:-1]}", content="secret post"),
    lambda c: c.post("/v1/inbox", content="secret post"),
    lambda c: c.post("/v1/inbox", content="secret post", headers={"Authorization": f"Basic {TOKEN}"}),
])
def test_a_bad_token_writes_nothing_and_its_body_is_not_logged(client, storage, caplog, call):
    with caplog.at_level(logging.WARNING, logger="muse_webhook"):
        response = call(client)
    assert response.status_code == 401 and storage.files == {}
    assert "invalid_token" in caplog.text and "secret post" not in caplog.text


def test_without_a_token_configured_every_call_is_refused_and_nothing_is_written(storage):
    client = queued_client(storage, token="too-short")
    assert client.post("/v1/inbox/too-short", content="x").status_code == 503
    assert storage.files == {}


def test_empty_and_oversized_bodies_write_nothing(client, storage):
    assert client.post(f"/v1/inbox/{TOKEN}", content="  ").status_code == 400
    assert client.post(f"/v1/inbox/{TOKEN}", content="x" * 256_001).status_code == 413
    assert storage.files == {}


def test_a_bucket_failure_answers_503_so_muse_sends_again():
    client = queued_client(FakeStorage(fail=True))
    response = client.post(f"/v1/inbox/{TOKEN}", json={"version": 1, "events": [GOOD]})
    assert response.status_code == 503 and response.json()["error"]["code"] == "storage_unavailable"


def test_the_read_routes_need_the_token_and_have_no_database_to_read(client):
    assert client.get("/v1/inbox/wrong-token-wrong-token-wrong-token-wrong/events").status_code == 401
    for route in ("events", "deliveries"):
        response = client.get(f"/v1/inbox/{TOKEN}/{route}")
        assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


def test_gcs_mode_has_no_database_engine(storage):
    runtime = build_runtime(Settings(token=TOKEN, inbox="gcs", bucket="b"), bucket=inbox.GcsInbox("b", client=storage))
    assert runtime.engine is None and runtime.inbox is not None


def test_a_file_is_never_overwritten_and_two_in_one_second_get_different_names(storage):
    bucket = inbox.GcsInbox("b", client=storage)
    now = datetime(2026, 11, 6, 16, 45, 32, tzinfo=timezone.utc)
    first, second = inbox.file_name(now), inbox.file_name(now)
    assert first != second and first.startswith("20261106T164532Z-")
    bucket.save(first, "{}")
    with pytest.raises(Conflict):
        bucket.save(first, "{}")


def test_file_names_are_utc_so_they_sort_in_arrival_order():
    chicago = timezone(timedelta(hours=-6))
    assert inbox.file_name(datetime(2026, 11, 6, 10, 45, 32, tzinfo=chicago)).startswith("20261106T164532Z-")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("EVENTS_SECRETS", "env")
    monkeypatch.setenv("MUSE_WEBHOOK_TOKEN", TOKEN)
    monkeypatch.delenv("MUSE_INBOX", raising=False)
    monkeypatch.delenv("MUSE_INBOX_BUCKET", raising=False)
    return monkeypatch


def test_the_inbox_mode_comes_from_the_environment(env):
    assert (load_settings().inbox, load_settings().bucket) == ("db", None)                  # the default: today's behaviour
    env.setenv("MUSE_INBOX", "GCS")
    env.setenv("MUSE_INBOX_BUCKET", "seatall-muse-inbox")
    assert (load_settings().inbox, load_settings().bucket) == ("gcs", "seatall-muse-inbox")


@pytest.mark.parametrize("mode, bucket, message", [("bucket", "b", "MUSE_INBOX must be one of"), ("gcs", None, "needs MUSE_INBOX_BUCKET")])
def test_a_bad_inbox_setting_stops_the_service_at_start(env, mode, bucket, message):
    env.setenv("MUSE_INBOX", mode)
    if bucket:
        env.setenv("MUSE_INBOX_BUCKET", bucket)
    get_runtime.cache_clear()
    try:
        with pytest.raises(ValueError, match=message):
            with TestClient(app):                                                           # runs the startup
                pass
    finally:
        get_runtime.cache_clear()
