"""`make seed-events` (scripts/seed_demo.py): demo events dated from today, local only, one set at a time."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app import store
from scripts import seed_demo


def test_demo_events_are_dated_from_today_and_marked_as_demo():
    today = date(2026, 3, 2)
    events = seed_demo.demo_events(today)
    assert len(events) == len(seed_demo.DEMO) >= 20
    days = {e.start_at.date() for e in events}
    assert min(days) == today + timedelta(days=3) and max(days) <= today + timedelta(days=28)
    assert all(e.url.startswith("https://example.org/demo-events/") and e.summary == seed_demo.NOTE for e in events)
    assert {e.category for e in events} >= {"music", "food_drink", "comedy_theatre", "arts_culture", "social"}
    assert any(e.is_free for e in events) and any(e.all_day for e in events)


@pytest.mark.parametrize("url", ["postgresql://u:p@10.1.2.3/seatall", "postgresql+psycopg://u:p@db.example.com:5432/seatall"])
def test_it_refuses_anything_but_a_local_database(url):
    with pytest.raises(SystemExit):
        seed_demo._local_only(url)
    seed_demo._local_only("postgresql+psycopg://u:p@localhost:5432/seatall")      # this machine is fine


def test_loading_twice_keeps_one_set(events_db, monkeypatch):
    monkeypatch.setattr(seed_demo, "get_engine", lambda: events_db)
    monkeypatch.setattr(seed_demo, "get_url", lambda name: "postgresql://u:p@localhost/x")
    seed_demo.main()
    seed_demo.main()
    with events_db.connect() as c:
        n, sources = c.execute(text("SELECT count(*), array_agg(DISTINCT s) FROM events.seatall_events, unnest(sources) s "
                                    "WHERE url LIKE 'https://example.org/demo-events/%'")).one()
    assert n == len(seed_demo.DEMO) and sources == ["demo"]
