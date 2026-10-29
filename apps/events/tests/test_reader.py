"""The main app's read-only role: it can search seatall_events and can do nothing else."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app import retrieval
from tests.test_embed import FakeEmbedder, add, db  # noqa: F401  (db is a fixture)
from app.embed import fill


def test_the_reader_runs_the_normal_search_including_a_mood(db, reader_db):  # noqa: F811
    add(db, "Candlelit jazz", "cozy romantic candlelit")
    fake = FakeEmbedder()
    fill(db, fake)
    today = date.today()
    q = retrieval.Query(start=today, end=today + timedelta(days=10), not_before=today + timedelta(days=1), mood_vector=fake.embed(["cozy candlelit"])[0])
    (row,) = retrieval.search(reader_db, q)
    assert row["title"] == "Candlelit jazz" and row["similarity"] is not None


@pytest.mark.parametrize("sql", [
    "INSERT INTO events.seatall_events (dedupe_key, title, category, start_at, url, confidence) VALUES ('k', 't', 'music', now(), 'https://x.example', 'official')",
    "UPDATE events.seatall_events SET title = 'x'",
    "DELETE FROM events.seatall_events",
    "TRUNCATE events.seatall_events",
])
def test_the_reader_cannot_change_events(db, reader_db, sql):  # noqa: F811
    add(db, "Jazz night")
    with pytest.raises(ProgrammingError, match="permission denied"):
        with reader_db.begin() as c:
            c.execute(text(sql))


@pytest.mark.parametrize("table", ["grok_events", "seatgeek_events", "chicago_events", "luma_events", "muse_events", "muse_deliveries", "ingest_runs"])
def test_the_reader_cannot_see_the_source_tables_or_logs(reader_db, table):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with reader_db.connect() as c:
            c.execute(text(f"SELECT count(*) FROM events.{table}"))


def test_the_reader_cannot_see_the_rest_of_the_database(reader_db):
    with pytest.raises(ProgrammingError, match="permission denied|does not exist"):
        with reader_db.connect() as c:
            c.execute(text("SELECT count(*) FROM public.users"))
