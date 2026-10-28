"""Cross-source dedupe: the same event listed by two sources becomes one compiled event; different events never do.

The golden pairs are real titles from our first SeatGeek / Choose Chicago / Grok runs (same Chicago day in each pair)."""

from datetime import date

import pytest
from sqlalchemy import text

from app import compile as compile_events
from app.match import same_event, venue_words
from app.sources.choose_chicago import ChooseChicagoAdapter
from app.sources.seatgeek import SeatGeekAdapter
from tests.test_compile import db, land, q  # noqa: F401  (db is a fixture)
from tests.test_source_choose_chicago import item as cc_item
from tests.test_source_seatgeek import event as sg_event


def ev(title, venue, lat=None, lng=None):
    return {"title": title, "venue_name": venue, "lat": lat, "lng": lng}


SAME = [
    (("Chicago Comedy Club", "Foundation Room at House of Blues Chicago"), ("Best of Chicago Comedy – Chicago", "The Foundation Room at House Of Blues – Chicago")),
    (("Orlando City SC at Chicago Fire FC", "Soldier Field"), ("Chicago Fire FC vs. Orlando City SC", "Soldier Field")),
    (("Father Mike Schmitz", "The Chicago Theatre"), ("Father Mike Schmitz – Parables: A Time of Reflection", "The Chicago Theatre")),
    (("Ron White", "The Chicago Theatre"), ("Ron White Live!", "The Chicago Theatre")),
    (("Ringling Bros. and Barnum & Bailey Circus", "Allstate Arena"), ("Ringling Bros. and Barnum & Bailey Circus - Rosemont", "Allstate Arena")),
    (("James Tom Mini-Tour, Casual Style", "House of Blues Chicago"), ("James Tom – Chicago, IL – Goes on a Mini-Tour", "House of Blues")),
    (("Nikki Glaser – The Stunning Tour", "The Chicago Theatre"), ("Nikki Glaser", "The Chicago Theatre")),
]


@pytest.mark.parametrize("a, b", SAME)
def test_the_same_event_from_two_sources_matches(a, b):
    assert same_event(ev(*a), ev(*b)) and same_event(ev(*b), ev(*a))


@pytest.mark.parametrize("a, b", [
    (("Ron White", "The Chicago Theatre"), ("Nikki Glaser", "The Chicago Theatre")),                      # two acts, one stage
    (("Dubbie & Friends", "House of Blues Chicago"), ("Rock the Ballroom", "Metro")),                     # other place
    (("Chicago Bears vs Packers", "Soldier Field"), ("Chicago Fire vs Orlando", "Soldier Field")),
    (("Open Mic", "House of Blues Chicago"), ("Ron White", "Foundation Room at House of Blues Chicago")),  # a room of the bigger venue, other show
    (("Jazz night", None), ("Jazz night", "Green Mill")),                                                 # no venue: never guess
])
def test_different_events_do_not_match(a, b):
    assert not same_event(ev(*a), ev(*b))


def test_the_same_spot_counts_as_the_same_place_when_the_names_differ():
    a = ev("Dubbie and Friends", "HOB", 41.8885, -87.6288)
    b = ev("Dubbie & Friends", "House of Blues Chicago", 41.8886, -87.6289)
    assert venue_words(a["venue_name"]) != venue_words(b["venue_name"]) and same_event(a, b)


def test_compile_merges_a_second_source_into_the_first_and_keeps_every_unique_event(db):  # noqa: F811
    sg, cc = SeatGeekAdapter(client_id="x"), ChooseChicagoAdapter(delay=0)
    sg_rows = [sg_event(1, "Ron White", local="2026-11-08T19:30:00"), sg_event(2, "Only on SeatGeek", local="2026-11-09T20:00:00")]
    for r in sg_rows[:1]:
        r["venue"]["name"] = "The Chicago Theatre"
    cc_rows = [cc_item(5, "Ron White Live!", "2026-11-08 20:00:00", "2026-11-08 22:00:00", venue={"venue": "The Chicago Theatre", "address": "175 N State St", "city": "Chicago", "province": "IL", "zip": "60601"}),
               cc_item(6, "Only on Choose Chicago", "2026-11-10 20:00:00", "2026-11-10 22:00:00")]
    land(db, sg, sg_rows)
    land(db, cc, cc_rows)
    compile_events.compile_source(db, sg, today=date(2026, 10, 19))
    counts = compile_events.compile_source(db, cc, today=date(2026, 10, 19))

    assert counts["inserted"] == 1 and counts["updated"] == 1                               # one joined, one new
    rows = q(db, "SELECT title, sources FROM events.seatall_events ORDER BY start_at")
    assert [(r["title"], r["sources"]) for r in rows] == [("Ron White", ["choose_chicago", "seatgeek"]), ("Only on SeatGeek", ["seatgeek"]), ("Only on Choose Chicago", ["choose_chicago"])]
    again = compile_events.compile_all(db, today=date(2026, 10, 19))                         # a second pass changes nothing
    assert sum(c["inserted"] for c in again.values()) == 0 and q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"] == 3
    linked = q(db, "SELECT count(DISTINCT seatall_event_id) AS n FROM (SELECT seatall_event_id FROM events.seatgeek_events UNION ALL SELECT seatall_event_id FROM events.chicago_events) t")
    assert linked[0]["n"] == 3 and q(db, "SELECT count(*) AS n FROM events.seatgeek_events")[0]["n"] == 2 and q(db, "SELECT count(*) AS n FROM events.chicago_events")[0]["n"] == 2


def test_two_listings_of_one_source_are_never_merged_by_similarity(db):  # noqa: F811
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(1, "Ron White", local="2026-11-08T19:30:00"), sg_event(2, "Ron White: Late Show", local="2026-11-08T22:30:00")])
    compile_events.compile_source(db, sg, today=date(2026, 10, 19))
    assert q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"] == 2        # two different listings stay two events
