"""muse-pull: deliveries waiting in the bucket are loaded into Postgres (MUSE_HOSTING_PLAN.md, G3). Fake bucket, test database."""

import json
import secrets
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.sources.muse import inbox
from app.sources.muse.inbox import DONE, INBOX, GcsInbox
from app.sources.muse.settings import Settings
from scripts import muse_pull
from scripts.muse_pull import PullStopped, pull
from tests.fake_storage import FakeStorage
from webhook.main import app, build_runtime, get_runtime

FIRST = datetime(2026, 11, 6, 16, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 11, 6, 17, 0, tzinfo=timezone.utc)
JAZZ = {"id": "muse-1", "title": "Jazz at the Green Mill", "category": "music", "starts_at": "2035-11-14T19:30:00",
        "venue": "Green Mill", "source_url": "https://www.greenmilljazz.com/"}
COMEDY = {"title": "Chicago Comedy Hour", "category": "comedy_theatre", "starts_at": "2035-11-15T21:30:00",
          "venue": "Laugh Factory", "source_url": "https://www.laughfactory.com/"}


@pytest.fixture
def db(events_db):
    def clear():
        with events_db.begin() as c:
            c.execute(text("TRUNCATE events.seatall_events, events.muse_deliveries, events.ingest_runs CASCADE"))
            c.execute(text("TRUNCATE events.muse_events"))
    clear()
    yield events_db
    clear()


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def bucket(storage):
    return GcsInbox("muse-inbox", client=storage)


def put(storage: FakeStorage, at: datetime, body) -> str:
    """A file as the webhook writes it (G2)."""
    raw = body if isinstance(body, str) else json.dumps(body)
    name = inbox.file_name(at)
    storage.files[f"{INBOX}{name}.json"] = inbox.file_body(at, {"content_type": "application/json", "user_agent": "Muse"}, raw.encode())
    return name


def chicago_start(db, title: str) -> str:
    with db.connect() as c:
        return c.execute(text("SELECT to_char(start_at AT TIME ZONE 'America/Chicago', 'YYYY-MM-DD HH24:MI') "
                              "FROM events.muse_events WHERE title = :t"), {"t": title}).scalar_one()


def test_files_load_oldest_first_and_move_to_done(db, storage, bucket):
    later = put(storage, LATER, {"version": 1, "events": [{**JAZZ, "starts_at": "2035-11-14T21:00:00"}]})    # a corrected time
    first = put(storage, FIRST, {"version": 1, "events": [JAZZ, COMEDY]})

    counts = pull(db, bucket)

    assert {k: counts[k] for k in ("files", "saved", "updated", "duplicates", "invalid")} == \
        {"files": 2, "saved": 2, "updated": 1, "duplicates": 0, "invalid": 0}
    assert chicago_start(db, "Jazz at the Green Mill") == "2035-11-14 21:00"                  # the later file came last
    assert storage.under(INBOX) == [] and storage.under(DONE) == [f"{DONE}{first}.json", f"{DONE}{later}.json"]
    with db.connect() as c:
        rows = c.execute(text("SELECT title, confidence FROM events.seatall_events ORDER BY title")).all()
    assert rows == [("Chicago Comedy Hour", "corroborated"), ("Jazz at the Green Mill", "corroborated")]


def test_each_delivery_keeps_the_time_muse_sent_it(db, storage, bucket):
    put(storage, LATER, {"version": 1, "events": [COMEDY]})
    put(storage, FIRST, {"version": 1, "events": [JAZZ]})
    pull(db, bucket)
    with db.connect() as c:
        times = c.execute(text("SELECT received_at, user_ref, format, raw_body IS NOT NULL FROM events.muse_deliveries ORDER BY received_at")).all()
    assert [t[0] for t in times] == [FIRST, LATER]
    assert all(t[1:] == ("muse", "structured", True) for t in times)


def test_a_second_run_adds_nothing_and_the_same_body_again_adds_no_event(db, storage, bucket):
    put(storage, FIRST, {"version": 1, "events": [COMEDY]})
    assert pull(db, bucket)["saved"] == 1
    assert pull(db, bucket) == {"files": 0, "saved": 0, "updated": 0, "duplicates": 0, "invalid": 0}   # nothing waiting, no compile

    put(storage, LATER, {"version": 1, "events": [COMEDY]})                                     # Muse sent it twice
    again = pull(db, bucket)
    assert (again["files"], again["saved"], again["duplicates"]) == (1, 0, 1)
    with db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 1


def test_a_failure_stops_there_and_leaves_that_file_in_the_inbox(db, storage, bucket):
    put(storage, FIRST, {"version": 1, "events": [JAZZ]})
    broken = put(storage, LATER, {"version": 1, "events": [COMEDY]})
    storage.unreadable.add(f"{INBOX}{broken}.json")

    with pytest.raises(PullStopped) as stopped:
        pull(db, bucket)

    assert stopped.value.name == broken and stopped.value.counts["files"] == 1
    assert storage.under(INBOX) == [f"{INBOX}{broken}.json"]
    with db.connect() as c:                                                                     # what loaded before the stop shows
        assert c.execute(text("SELECT title FROM events.seatall_events")).scalars().all() == ["Jazz at the Green Mill"]

    storage.unreadable.clear()                                                                  # running it again picks it up
    assert pull(db, bucket)["saved"] == 1 and storage.under(INBOX) == []


def test_a_plain_text_delivery_reads_dates_from_the_day_it_was_received(db, storage, bucket):
    put(storage, datetime(2035, 10, 1, 15, 0, tzinfo=timezone.utc), "jazz night @ Green Mill Oct 16, 9 PM")
    counts = pull(db, bucket)
    assert counts["saved"] == 1
    assert chicago_start(db, "Jazz night") == "2035-10-16 21:00"


def test_what_the_webhook_queues_is_what_the_pull_loads(db, storage, bucket):
    token = secrets.token_urlsafe(32)
    runtime = build_runtime(Settings(token=token, inbox="gcs", bucket="muse-inbox"), bucket=bucket)
    app.dependency_overrides[get_runtime] = lambda: runtime
    try:
        reply = TestClient(app).post(f"/v1/inbox/{token}", json={"version": 1, "events": [JAZZ, {**COMEDY, "venu": "typo"}]}).json()
    finally:
        app.dependency_overrides.clear()

    counts = pull(db, bucket)

    assert (reply["events_queued"], reply["invalid_events"]) == (1, 1)
    assert (counts["saved"], counts["invalid"]) == (1, 1)
    assert storage.under(DONE) == [f"{DONE}{reply['delivery_id']}.json"]
    with db.connect() as c:
        assert c.execute(text("SELECT title FROM events.seatall_events")).scalars().all() == ["Jazz at the Green Mill"]


def test_dry_run_lists_what_is_waiting_and_changes_nothing(storage, monkeypatch, capsys):
    name = put(storage, FIRST, {"version": 1, "events": [JAZZ]})
    monkeypatch.setattr(muse_pull, "GcsInbox", lambda bucket: GcsInbox(bucket, client=storage))
    assert muse_pull.main(["--bucket", "muse-inbox", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "1 delivery(ies) waiting in gs://muse-inbox/muse/inbox/" in out and name in out
    assert storage.under(INBOX) == [f"{INBOX}{name}.json"]


def test_it_needs_a_bucket(monkeypatch):
    monkeypatch.delenv("MUSE_INBOX_BUCKET", raising=False)
    with pytest.raises(SystemExit):
        muse_pull.main([])
