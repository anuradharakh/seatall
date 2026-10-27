"""Only tomorrow onwards: nothing past, nothing today; a multi-day event still running stays."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from app import ingest, store
from app.sources.base import Window
from app.events import Event
from app.retrieval import Query, search
from app.scope import earliest_day, too_soon

CHI = ZoneInfo("America/Chicago")
TODAY = date(2026, 10, 19)


def make(title, start, end=None, source_id=None):
    return Event(title=title, category="music", start_at=start, end_at=end, venue_name="Hall", url="https://example.org/e",
                 source="grok", source_id=source_id or title)


def test_the_earliest_day_is_tomorrow_in_chicago_not_utc(monkeypatch):
    monkeypatch.delenv("EVENTS_MIN_DAYS_AHEAD", raising=False)
    late_evening_chicago = datetime(2026, 10, 20, 3, 0, tzinfo=timezone.utc)          # 10 pm on the 19th in Chicago
    assert earliest_day(late_evening_chicago) == date(2026, 10, 20)
    assert earliest_day(today=TODAY) == date(2026, 10, 20)
    monkeypatch.setenv("EVENTS_MIN_DAYS_AHEAD", "0")
    assert earliest_day(today=TODAY) == TODAY


def test_events_over_before_tomorrow_are_too_soon():
    tomorrow = earliest_day(today=TODAY)
    assert too_soon(make("Yesterday", datetime(2026, 10, 18, 20, 0, tzinfo=CHI)), tomorrow)
    assert too_soon(make("Tonight", datetime(2026, 10, 19, 23, 30, tzinfo=CHI)), tomorrow)
    assert too_soon(make("All day today", datetime(2026, 10, 19, 0, 0, tzinfo=CHI)), tomorrow)
    assert not too_soon(make("Tomorrow at midnight", datetime(2026, 10, 20, 0, 0, tzinfo=CHI)), tomorrow)
    assert not too_soon(make("Next month", datetime(2026, 11, 7, 19, 0, tzinfo=CHI)), tomorrow)
    market = make("Christkindlmarket", datetime(2026, 10, 1, 10, 0, tzinfo=CHI), end=datetime(2026, 12, 24, 20, 0, tzinfo=CHI))
    assert not too_soon(market, tomorrow)                                                 # started long ago, still running
    assert too_soon(make("Ended yesterday", datetime(2026, 10, 1, 10, 0, tzinfo=CHI), end=datetime(2026, 10, 18, 20, 0, tzinfo=CHI)), tomorrow)


class Adapter:
    name = "grok"
    table = "grok_events"
    last_cost_usd = None
    ITEMS = [("Yesterday", datetime(2026, 10, 18, 20, 0, tzinfo=CHI)), ("Tonight", datetime(2026, 10, 19, 21, 0, tzinfo=CHI)),
             ("Tomorrow", datetime(2026, 10, 20, 20, 0, tzinfo=CHI)), ("In five days", datetime(2026, 10, 24, 20, 0, tzinfo=CHI))]

    def fetch(self, window):
        return [{"title": t, "start": d.isoformat()} for t, d in self.ITEMS]

    def normalize(self, item, window):
        return make(item["title"], datetime.fromisoformat(item["start"]))

    def landing_row(self, item, event):
        return {"event_id": event.source_id, "title": event.title, "start_at": event.start_at, "url": event.url, "raw": item}


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def titles(db):
    with db.connect() as c:
        return sorted(c.execute(text("SELECT title FROM events.seatall_events")).scalars())


def test_ingest_keeps_tomorrow_onwards_and_reports_what_it_dropped(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    result = ingest.run(db, Adapter(), Window(date(2026, 10, 18), date(2026, 10, 31)), today=TODAY)
    assert (result["fetched"], result["inserted"], result["too_soon"]) == (4, 2, 2)
    assert titles(db) == ["In five days", "Tomorrow"]


def test_the_next_ingest_deletes_what_has_since_passed(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    ingest.run(db, Adapter(), Window(date(2026, 10, 18), date(2026, 10, 31)), today=TODAY)
    later = ingest.run(db, Adapter(), Window(date(2026, 10, 18), date(2026, 10, 31)), today=date(2026, 10, 24))     # five days on
    assert titles(db) == [] and later["deleted_expired"] == 2                           # both are now over (or today), so both are deleted


def test_the_default_windows_start_tomorrow():
    first, second = ingest.month_windows(earliest_day(today=date(2026, 10, 19)))
    assert (first.start, first.end) == (date(2026, 10, 20), date(2026, 10, 31)) and second.start == date(2026, 11, 1)


def test_retrieval_never_starts_before_the_callers_earliest_day(db):
    store.upsert_events(db, [make("Today", datetime(2026, 10, 19, 21, 0, tzinfo=CHI), source_id="a"),
                             make("Tomorrow", datetime(2026, 10, 20, 21, 0, tzinfo=CHI), source_id="b")])
    with db.begin() as c:
        c.execute(text("UPDATE events.seatall_events SET confidence = 'official'"))
    wide = Query(date(2026, 10, 19), date(2026, 10, 31), min_confidence="unconfirmed")
    assert {r["title"] for r in search(db, wide)} == {"Today", "Tomorrow"}                # no clamp unless the caller asks
    clamped = Query(date(2026, 10, 19), date(2026, 10, 31), not_before=date(2026, 10, 20), min_confidence="unconfirmed")
    assert [r["title"] for r in search(db, clamped)] == ["Tomorrow"]
