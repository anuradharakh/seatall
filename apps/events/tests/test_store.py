"""Merging and idempotent writes against the real events schema."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import store
from app.events import Event

CHI = timezone(timedelta(hours=-6))
START = datetime(2026, 11, 7, 19, 30, tzinfo=CHI)


def make(source="grok", source_id="g1", **over):
    base = dict(title="Jazz Night", start_at=START, venue_name="Green Mill", url="https://venue.example/jazz",
                source=source, source_id=source_id, raw={"n": 1})
    return Event(**{**base, **over})


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def rows(db, sql="SELECT * FROM events.seatall_events"):
    with db.connect() as c:
        return c.execute(text(sql)).mappings().all()


def test_a_new_event_is_inserted_with_its_source(db):
    assert store.upsert_events(db, [make()]) == {"inserted": 1, "updated": 0, "skipped": 0}
    (event,) = rows(db)
    assert event["title"] == "Jazz Night" and event["confidence"] == "unconfirmed" and event["status"] == "active"
    assert event["sources"] == ["grok"] and event["source_count"] == 1


def test_ingesting_the_same_batch_again_changes_nothing(db):
    store.upsert_events(db, [make()])
    assert store.upsert_events(db, [make()]) == {"inserted": 0, "updated": 0, "skipped": 1}
    assert len(rows(db)) == 1 and rows(db)[0]["source_count"] == 1


def test_two_sources_become_one_event_with_the_better_source_winning_each_field(db):
    store.upsert_events(db, [make(summary="From X", price_text="unknown price", confidence="unconfirmed")])
    result = store.upsert_events(db, [make("seatgeek", "sg9", title="Jazz Night!", start_at=START.replace(hour=20),
                                           price_text="$25", summary="From SeatGeek", confidence="official",
                                           lat=41.9, lng=-87.6)])
    assert result["inserted"] == 0 and result["updated"] == 1
    (e,) = rows(db)
    assert e["start_at"] == START.replace(hour=20) and e["price_text"] == "$25"      # SeatGeek wins time and price
    assert e["summary"] == "From X"                                                  # Grok wins the summary
    assert (e["lat"], e["confidence"]) == (41.9, "official")                         # blanks are filled, confidence goes up
    assert e["sources"] == ["grok", "seatgeek"] and e["source_count"] == 2


def test_a_worse_source_never_overwrites_a_better_one_but_fills_blanks(db):
    store.upsert_events(db, [make("seatgeek", "sg1", price_text="$25", confidence="official")])
    store.upsert_events(db, [make("grok", "g1", price_text="about $40", address="9 Z St", start_at=START.replace(hour=22))])
    (e,) = rows(db)
    assert e["price_text"] == "$25" and e["start_at"] == START and e["address"] == "9 Z St"


def test_two_unconfirmed_sources_agreeing_are_corroborated(db):
    store.upsert_events(db, [make("grok", "g1")])
    store.upsert_events(db, [make("choose_chicago", "cc1")])
    assert rows(db)[0]["confidence"] == "corroborated"


def test_a_source_row_keeps_its_event_even_if_the_title_changes(db):
    """Identity comes from the landing row's link, not from the title (which is part of the dedupe key)."""
    counts, ids = store.upsert_events_with_ids(db, [make(price_text="$10")])
    eid = ids[("grok", "g1")]
    store.save_source_rows(db, "grok_events", [{"event_id": "g1", "title": "Jazz Night", "start_at": START, "url": "https://venue.example/jazz", "raw": {}}])
    with db.begin() as c:
        c.execute(text("UPDATE events.grok_events SET seatall_event_id = :e"), {"e": eid})
    result = store.upsert_events(db, [make(title="Jazz Night: Late Show", price_text="$15")])
    assert result["updated"] == 1 and len(rows(db)) == 1
    e = rows(db)[0]
    assert e["price_text"] == "$15" and e["title"] == "Jazz Night"          # title is not overwritten (it keys the event)


def test_confidence_never_goes_down(db):
    store.upsert_events(db, [make(confidence="official")])
    store.upsert_events(db, [make(confidence="unconfirmed")])
    assert rows(db)[0]["confidence"] == "official"


def test_expired_events_are_deleted_with_their_sources_but_running_and_future_ones_stay(db):
    from datetime import date
    now = datetime.now(timezone.utc)
    store.upsert_events(db, [
        make(source_id="old", title="Last week", start_at=now - timedelta(days=7)),
        make(source_id="today", title="Tonight", start_at=now.replace(hour=23, minute=59)),
        make(source_id="running", title="Long market", start_at=now - timedelta(days=20), end_at=now + timedelta(days=20)),
        make(source_id="soon", title="Next week", start_at=now + timedelta(days=7)),
    ])
    tomorrow = (now.astimezone(timezone(timedelta(hours=-6))) + timedelta(days=1)).date()
    deleted = store.delete_expired(db, tomorrow)
    assert deleted >= 1 and {r["title"] for r in rows(db)} >= {"Long market", "Next week"}
    assert "Last week" not in {r["title"] for r in rows(db)}
    assert store.delete_expired(db, date(2000, 1, 1)) == 0


def test_a_batch_is_all_or_nothing(db):
    bad = make(source_id="g2", title="Other")
    bad.__dict__["category"] = "not-a-category"                              # slips past the model, the database refuses it
    with pytest.raises(Exception):
        store.upsert_events(db, [make(), bad])
    assert rows(db) == []


def test_ingest_runs_are_recorded(db):
    run = store.start_run(db, "grok", datetime(2026, 11, 1).date(), datetime(2026, 11, 30).date())
    store.finish_run(db, run, fetched=3, counts={"inserted": 2, "updated": 0, "skipped": 1}, cost_usd=0.1234)
    (r,) = rows(db, "SELECT * FROM events.ingest_runs")
    assert (r["fetched"], r["inserted"], r["skipped"], float(r["estimated_cost_usd"]), r["error"]) == (3, 2, 1, 0.1234, None)
    assert r["finished_at"] is not None
    run2 = store.start_run(db, "grok", None, None)
    store.finish_run(db, run2, 0, {}, error="HTTP 429 " + "x" * 600)
    assert len(rows(db, "SELECT error FROM events.ingest_runs WHERE error IS NOT NULL")[0]["error"]) == 500
