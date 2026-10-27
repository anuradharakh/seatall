"""Retrieval over a seeded events table: the golden queries, plus the rules each part must keep."""

import pytest
from sqlalchemy import text

from app import retrieval, store
from app.retrieval import Query, search
from tests.golden import GOLDEN, LOOP, NOV, SEED, ev


@pytest.fixture(scope="module")
def seeded(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    store.upsert_events(events_db, SEED)
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def titles(rows):
    return [r["title"] for r in rows]


@pytest.mark.parametrize("name,query,expected,forbidden", GOLDEN, ids=[g[0] for g in GOLDEN])
def test_golden_query(seeded, name, query, expected, forbidden):
    found = titles(search(seeded, query))
    missing = [t for t in expected if t not in found]
    assert not missing, f"{name}: missing {missing} in {found}"
    assert not [t for t in forbidden if t in found], f"{name}: unwanted {[t for t in forbidden if t in found]}"


def test_recall_at_6_over_the_golden_set_is_perfect(seeded):
    hits = total = 0
    for _, query, expected, _ in GOLDEN:
        found = titles(search(seeded, query))
        hits += sum(t in found for t in expected)
        total += len(expected)
    assert (hits, total) == (total, total), f"recall@6 = {hits}/{total}"


def test_default_hides_single_source_unconfirmed_events(seeded):
    found = titles(search(seeded, Query(*NOV, limit=50)))
    assert "KATSEYE" not in found and "Pop-up supper club" not in found
    assert "KATSEYE" in titles(search(seeded, Query(*NOV, min_confidence="unconfirmed", limit=50)))


def test_recurring_series_appear_once_and_one_room_cannot_fill_the_list(seeded):
    found = titles(search(seeded, Query(*NOV, limit=50)))
    assert found.count("Randolph Street Market") == 1
    rows = search(seeded, Query(*NOV, categories=["music"], limit=50))
    venues = [r["venue_name"] for r in rows]
    assert venues.count("Green Mill") == 2 and venues.count("House of Blues Chicago") == 2


def test_cancelled_and_past_events_are_never_returned(seeded):
    with seeded.begin() as c:
        c.execute(text("UPDATE events.seatall_events SET status = 'cancelled' WHERE title = 'Dave Matthews Band'"))
        c.execute(text("UPDATE events.seatall_events SET status = 'past' WHERE title = 'Dubbie & Friends'"))
    try:
        found = titles(search(seeded, Query(*NOV, limit=50)))
        assert "Dave Matthews Band" not in found and "Dubbie & Friends" not in found
    finally:
        with seeded.begin() as c:
            c.execute(text("UPDATE events.seatall_events SET status = 'active'"))


def test_nearer_and_sooner_events_rank_higher_and_distance_is_reported(seeded):
    rows = search(seeded, Query(*NOV, *LOOP, radius_km=5, categories=["music"], limit=50))
    by_title = {r["title"]: r for r in rows}
    assert by_title["Dubbie & Friends"]["distance_km"] < 1.0
    assert "Trippie Redd: Non-Disclosure Agreement Tour" not in by_title                    # Uptown is beyond 5 km of the Loop
    assert rows[0]["title"] == "Dubbie & Friends"


def test_events_without_coordinates_are_kept_with_no_distance(seeded):
    rows = search(seeded, Query(*NOV, *LOOP, radius_km=3, categories=["comedy_theatre"]))
    assert titles(rows) == ["312 Comedy Festival"] and rows[0]["distance_km"] is None


def test_keywords_rank_but_never_exclude(seeded):
    plain = titles(search(seeded, Query(*NOV, limit=50)))
    ranked = titles(search(seeded, Query(*NOV, keywords=["comedy"], limit=50)))
    assert sorted(plain) == sorted(ranked)                      # same events, only the order changes
    assert ranked[0] == "312 Comedy Festival"


def test_results_carry_what_the_chat_needs(seeded):
    row = search(seeded, Query(*NOV, categories=["comedy_theatre"]))[0]
    assert set(row) >= {"id", "title", "category", "start_at", "venue_name", "url", "confidence", "sources", "score", "is_free", "price_text"}
    assert row["sources"] == ["grok"] and row["url"].startswith("https://")


def test_an_empty_window_gives_an_empty_list(seeded):
    from datetime import date
    assert search(seeded, Query(date(2027, 6, 1), date(2027, 6, 2))) == []
