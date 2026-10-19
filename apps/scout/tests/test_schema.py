"""Every constraint in the events schema is proven by an insert that must fail (or pass)."""

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.conftest import alembic_config

GOOD = dict(key="k1", title="Jazz night", category="music", start="2026-11-07 19:00-06", url="https://venue.example/jazz")


@pytest.fixture
def conn(events_db):
    with events_db.connect() as c:
        c.execute(text("TRUNCATE events.events, events.ingest_runs CASCADE"))
        c.commit()
        yield c
        c.rollback()
        c.execute(text("TRUNCATE events.events, events.ingest_runs CASCADE"))
        c.commit()


def add_event(c, **over):
    row = {**GOOD, **over}
    cols = {"dedupe_key": row.pop("key"), "title": row.pop("title"), "category": row.pop("category"),
            "start_at": row.pop("start"), "url": row.pop("url"), "confidence": row.pop("confidence", "official"), **row}
    c.execute(text(f"INSERT INTO events.events ({', '.join(cols)}) VALUES ({', '.join(':' + k for k in cols)})"), cols)


def rejects(conn, **over):
    with pytest.raises(IntegrityError):
        add_event(conn, **over)
    conn.rollback()


def test_a_valid_event_is_accepted_with_defaults_and_search_text(conn):
    add_event(conn, venue_name="Green Mill", summary="Live jazz")
    row = conn.execute(text("SELECT status, all_day, timezone, search_text @@ to_tsquery('english','jazz & mill') "
                            "FROM events.events")).one()
    assert row == ("active", False, "America/Chicago", True)


def test_bad_values_are_rejected(conn):
    rejects(conn, title="")
    rejects(conn, title="x" * 201)
    rejects(conn, category="conference")
    rejects(conn, confidence="sure")
    rejects(conn, status="maybe")
    rejects(conn, url="http://plain.example/x")
    rejects(conn, image_url="http://plain.example/x.jpg")
    rejects(conn, summary="s" * 281)
    rejects(conn, price_min_cents=-1)
    rejects(conn, end_at="2026-11-07 18:00-06")                  # ends before it starts
    rejects(conn, lat=41.9)                                      # latitude without longitude
    rejects(conn, lat=95, lng=-87.6)
    rejects(conn, lat=41.9, lng=-190)


def test_dedupe_key_is_unique(conn):
    add_event(conn)
    rejects(conn)


def test_sources_are_unique_per_source_id_and_cascade(conn):
    add_event(conn)
    eid = conn.execute(text("SELECT id FROM events.events")).scalar()
    src = "INSERT INTO events.event_sources (event_id, source, source_id, raw) VALUES (:e, :s, :i, '{}'::jsonb)"
    conn.execute(text(src), {"e": eid, "s": "grok", "i": "a"})
    conn.execute(text(src), {"e": eid, "s": "seatgeek", "i": "a"})        # same id, other source: fine
    with pytest.raises(IntegrityError):
        conn.execute(text(src), {"e": eid, "s": "grok", "i": "a"})
    conn.rollback()
    with pytest.raises(IntegrityError):
        conn.execute(text(src), {"e": eid, "s": "twitter", "i": "z"})
    conn.rollback()
    conn.execute(text("DELETE FROM events.events"))
    assert conn.execute(text("SELECT count(*) FROM events.event_sources")).scalar() == 0


def test_ingest_run_rules(conn):
    ok = "INSERT INTO events.ingest_runs (source, window_start, window_end, fetched) VALUES ('grok', :a, :b, :n)"
    conn.execute(text(ok), {"a": "2026-11-01", "b": "2026-11-30", "n": 3})
    for a, b, n in (("2026-11-30", "2026-11-01", 0), ("2026-11-01", "2026-11-30", -1)):
        with pytest.raises(IntegrityError):
            conn.execute(text(ok), {"a": a, "b": b, "n": n})
        conn.rollback()


def test_embedding_takes_768_dimensions_only(conn):
    add_event(conn)
    conn.execute(text("UPDATE events.events SET embedding = (SELECT array_agg(0.5)::real[] FROM generate_series(1,768))::vector"))
    with pytest.raises(Exception):
        conn.execute(text("UPDATE events.events SET embedding = '[1,2,3]'::vector"))
    conn.rollback()


def test_migration_is_reversible(events_db):
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    with events_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'events' "
                              "AND table_name IN ('events','event_sources','ingest_runs')")).scalar() == 0
    command.upgrade(cfg, "head")
    with events_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'events' "
                              "AND table_name IN ('events','event_sources','ingest_runs')")).scalar() == 3
