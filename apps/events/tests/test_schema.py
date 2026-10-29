"""Every constraint in the events schema is proven by an insert that must fail (or pass)."""

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.conftest import alembic_config

TABLES = ["seatall_events", "ingest_runs", "luma_events", "seatgeek_events", "chicago_events", "grok_events", "muse_events", "muse_deliveries", "muse_tokens"]
GOOD = dict(key="k1", title="Jazz night", category="music", start="2026-11-07 19:00-06", url="https://venue.example/jazz")


@pytest.fixture
def conn(events_db):
    with events_db.connect() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
        c.commit()
        yield c
        c.rollback()
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
        c.commit()


def add_event(c, **over):
    row = {**GOOD, **over}
    cols = {"dedupe_key": row.pop("key"), "title": row.pop("title"), "category": row.pop("category"),
            "start_at": row.pop("start"), "url": row.pop("url"), "confidence": row.pop("confidence", "official"), **row}
    c.execute(text(f"INSERT INTO events.seatall_events ({', '.join(cols)}) VALUES ({', '.join(':' + k for k in cols)})"), cols)


def rejects(conn, **over):
    with pytest.raises(IntegrityError):
        add_event(conn, **over)
    conn.rollback()


def test_a_valid_event_is_accepted_with_defaults_and_search_text(conn):
    add_event(conn, venue_name="Green Mill", summary="Live jazz")
    row = conn.execute(text("SELECT status, all_day, timezone, search_text @@ to_tsquery('english','jazz & mill') "
                            "FROM events.seatall_events")).one()
    assert row == ("active", False, "America/Chicago", True)


def test_bad_values_are_rejected(conn):
    rejects(conn, title="")
    rejects(conn, title="x" * 201)
    rejects(conn, category="conference")
    add_event(conn, category="social", key="social|beat kitchen|2026-11-12")           # get-togethers are a category since 0005
    conn.rollback()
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


def test_ingest_run_rules(conn):
    ok = "INSERT INTO events.ingest_runs (source, window_start, window_end, fetched) VALUES ('grok', :a, :b, :n)"
    conn.execute(text(ok), {"a": "2026-11-01", "b": "2026-11-30", "n": 3})
    for a, b, n in (("2026-11-30", "2026-11-01", 0), ("2026-11-01", "2026-11-30", -1)):
        with pytest.raises(IntegrityError):
            conn.execute(text(ok), {"a": a, "b": b, "n": n})
        conn.rollback()


def test_embedding_takes_768_dimensions_only(conn):
    add_event(conn)
    conn.execute(text("UPDATE events.seatall_events SET embedding = (SELECT array_agg(0.5)::real[] FROM generate_series(1,768))::vector, "
                      "embedding_model = 'm', embedding_hash = 'h', embedded_at = now()"))
    with pytest.raises(Exception):
        conn.execute(text("UPDATE events.seatall_events SET embedding = '[1,2,3]'::vector"))
    conn.rollback()


def test_migration_is_reversible(events_db):
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    with events_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'events' "
                              "AND table_name = ANY(:names)"), {"names": TABLES}).scalar() == 0
    command.upgrade(cfg, "head")
    with events_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'events' "
                              "AND table_name = ANY(:names)"), {"names": TABLES}).scalar() == len(TABLES)


SOURCE_ROWS = {   # the least each source table needs
    "luma_events": "event_id, title, url, start_at, raw",
    "seatgeek_events": "event_id, title, start_at, url, raw",
    "chicago_events": "event_id, title, start_at, listing_url, raw",
    "grok_events": "event_id, title, start_at, url, raw",
    "muse_events": "event_id, title, raw",
}


def add_source_row(c, table, event_id="s1", seatall_event_id=None):
    cols = SOURCE_ROWS[table]
    vals = {"event_id": event_id, "title": "Show", "url": "https://x.example/e", "listing_url": "https://x.example/e",
            "start_at": "2026-11-07 19:00-06", "raw": "{}"}
    names = [n.strip() for n in cols.split(",")]
    sql = f"INSERT INTO events.{table} ({cols}{', seatall_event_id' if seatall_event_id else ''}) VALUES (" + ", ".join(
        f"CAST(:{n} AS jsonb)" if n == "raw" else f":{n}" for n in names) + (", :link" if seatall_event_id else "") + ")"
    c.execute(text(sql), {**{n: vals[n] for n in names}, "link": seatall_event_id})


@pytest.mark.parametrize("table", list(SOURCE_ROWS))
def test_each_source_table_takes_a_row_and_refuses_the_same_id_twice(conn, table):
    for t in SOURCE_ROWS:
        conn.execute(text(f"TRUNCATE events.{t}"))
    add_source_row(conn, table)
    with pytest.raises(IntegrityError):
        add_source_row(conn, table)
    conn.rollback()


@pytest.mark.parametrize("table", list(SOURCE_ROWS))
def test_a_source_row_points_at_its_compiled_event_and_survives_its_deletion(conn, table):
    add_event(conn)
    eid = conn.execute(text("SELECT id FROM events.seatall_events")).scalar()
    add_source_row(conn, table, "link-1", seatall_event_id=str(eid))
    assert conn.execute(text(f"SELECT seatall_event_id FROM events.{table} WHERE event_id = 'link-1'")).scalar() == eid
    conn.execute(text("DELETE FROM events.seatall_events"))
    row = conn.execute(text(f"SELECT seatall_event_id FROM events.{table} WHERE event_id = 'link-1'")).one()
    assert row[0] is None                                           # the raw row stays, so the compile can be redone
    conn.execute(text(f"DELETE FROM events.{table}"))


def test_luma_hidden_address_rule_and_the_compiled_table_source_fields(conn):
    conn.execute(text("TRUNCATE events.luma_events"))
    ok = "INSERT INTO events.luma_events (event_id, title, url, start_at, raw, address_hidden, address) VALUES ('h1', 'x', 'https://x.example', now(), '{}'::jsonb, :h, :a)"
    conn.execute(text(ok), {"h": True, "a": None})
    with pytest.raises(IntegrityError):
        conn.execute(text(ok.replace("'h1'", "'h2'")), {"h": True, "a": "1 Main St"})        # hidden means no address
    conn.rollback()
    add_event(conn)
    assert conn.execute(text("SELECT sources, source_count FROM events.seatall_events")).one() == ([], 0)
    with pytest.raises(IntegrityError):
        conn.execute(text("UPDATE events.seatall_events SET source_count = -1"))
    conn.rollback()


def test_runs_accept_all_five_sources_and_check_status_and_counts(conn):
    ins = "INSERT INTO events.ingest_runs (source, status, calls, failed_calls) VALUES (:s, :st, :c, :f)"
    for src in ("grok", "seatgeek", "choose_chicago", "luma", "muse"):
        conn.execute(text(ins), {"s": src, "st": "ok", "c": 3, "f": 0})
    for args in ({"s": "twitter", "st": "ok", "c": 0, "f": 0}, {"s": "luma", "st": "weird", "c": 0, "f": 0}, {"s": "luma", "st": "ok", "c": -1, "f": 0}):
        with pytest.raises(IntegrityError):
            conn.execute(text(ins), args)
        conn.rollback()


def test_down_to_the_first_layout_and_back_up_again(events_db):
    cfg = alembic_config()
    command.downgrade(cfg, "0001")
    with events_db.connect() as c:
        names = {r[0] for r in c.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'events'"))}
        assert {"events", "event_sources", "ingest_runs"} <= names and "seatall_events" not in names and "luma_events" not in names
    command.upgrade(cfg, "head")
    with events_db.connect() as c:
        assert c.execute(text("SELECT to_regclass('events.seatall_events') IS NOT NULL")).scalar() is True


def test_downgrading_past_0005_moves_social_events_to_festivals_and_upgrading_again_works(events_db):
    cfg = alembic_config()
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
        add_event(c, category="social", key="trivia|beat kitchen|2026-11-12")
    command.downgrade(cfg, "0004")
    with events_db.connect() as c:
        assert c.execute(text("SELECT category FROM events.seatall_events")).scalar() == "festival_celebration"
    command.upgrade(cfg, "head")
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
