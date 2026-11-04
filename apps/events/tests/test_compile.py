"""Landing rows and the compile step: each source keeps its own row, the compile builds seatall_events from them."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import compile as compile_events
from app import store
from app.sources.base import Window
from app.sources.choose_chicago import ChooseChicagoAdapter
from app.sources.grok import GrokAdapter
from app.sources.muse import MuseAdapter
from app.sources.muse import store as muse_store
from app.sources.seatgeek import SeatGeekAdapter
from tests.test_source_choose_chicago import item as cc_item
from tests.test_source_seatgeek import event as sg_event

TODAY = date(2026, 10, 19)
WINDOW = Window(date(2026, 11, 1), date(2026, 11, 30))


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def land(db, adapter, items):
    """What ingest does after the fetch: normalize each item and save its landing row."""
    rows = []
    for i in items:
        e = adapter.normalize(i, WINDOW)
        if e is not None:
            rows.append(adapter.landing_row(i, e))
    return store.save_source_rows(db, adapter.table, rows)


def q(db, sql, **params):
    with db.connect() as c:
        return c.execute(text(sql), params).mappings().all()


def test_landing_rows_are_upserted_keep_first_seen_and_refuse_unknown_columns(db):
    sg = SeatGeekAdapter(client_id="x")
    assert land(db, sg, [sg_event(1), sg_event(2, "Other show")]) == {"new": 2, "updated": 0}
    first = q(db, "SELECT first_seen_at, last_seen_at FROM events.seatgeek_events WHERE event_id = '1'")[0]
    assert land(db, sg, [sg_event(1, stats={"lowest_price": 60})]) == {"new": 0, "updated": 1}
    again = q(db, "SELECT first_seen_at, last_seen_at, lowest_price, taxonomies, performers, raw->>'id' AS raw_id FROM events.seatgeek_events WHERE event_id = '1'")[0]
    assert again["first_seen_at"] == first["first_seen_at"] and again["last_seen_at"] >= first["last_seen_at"]
    assert float(again["lowest_price"]) == 60 and again["taxonomies"] == ["concert", "music"] and again["raw_id"] == "1"
    with pytest.raises(ValueError, match="no column"):
        store.save_source_rows(db, "seatgeek_events", [{"event_id": "9", "title": "x", "start_at": "2026-11-07", "url": "https://x.example", "raw": {}, "bogus": 1}])
    with pytest.raises(ValueError, match="unknown landing table"):
        store.save_source_rows(db, "events; drop table x", [])


def test_compile_builds_the_app_table_from_landing_rows_and_links_them_back(db):
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(1), sg_event(2, "Saturday Night Comedy", tax=("comedy",))])
    counts = compile_events.compile_source(db, sg, today=TODAY)
    assert (counts["inserted"], counts["too_soon"], counts["out_of_scope"]) == (2, 0, 0)
    events = q(db, "SELECT id, title, sources, source_count FROM events.seatall_events ORDER BY title")
    assert [e["title"] for e in events] == ["Dubbie & Friends", "Saturday Night Comedy"] and events[0]["sources"] == ["seatgeek"]
    links = q(db, "SELECT event_id, seatall_event_id FROM events.seatgeek_events ORDER BY event_id")
    assert {l["seatall_event_id"] for l in links} == {e["id"] for e in events}
    again = compile_events.compile_source(db, sg, today=TODAY)                       # idempotent
    assert (again["inserted"], again["updated"], again["skipped"]) == (0, 0, 2)


def test_the_compiled_table_can_be_wiped_and_rebuilt_from_the_landing_rows_alone(db):
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(1), sg_event(2, "Other show")])
    compile_events.compile_source(db, sg, today=TODAY)
    with db.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))
    assert q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"] == 0
    assert q(db, "SELECT count(*) AS n FROM events.seatgeek_events WHERE seatall_event_id IS NULL")[0]["n"] == 2     # rows survive, unlinked
    rebuilt = compile_events.compile_source(db, sg, today=TODAY)                      # no fetch, no network, no cost
    assert rebuilt["inserted"] == 2 and q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"] == 2


def test_the_same_show_from_two_sources_is_one_event_and_both_landing_rows_point_at_it(db):
    sg, grok = SeatGeekAdapter(client_id="x"), GrokAdapter(api_key="x", handles=["HOBChicago"], tools=("x",))
    post = "https://x.com/HOBChicago/status/2110489194246357262"
    g_item = {"title": "Dubbie & Friends", "category": "music", "start": "2026-11-13", "venue": "House of Blues Chicago",
              "price_text": "$15 GA", "post_url": post, "link": "https://auravisprod.org/shows/dubbie-and-friends",
              "_cited": ["https://x.com/i/status/2110489194246357262"]}
    land(db, grok, [g_item])
    land(db, sg, [sg_event(7, "Dubbie & Friends")])
    compile_events.compile_source(db, grok, today=TODAY)
    compile_events.compile_source(db, sg, today=TODAY)
    (event,) = q(db, "SELECT * FROM events.seatall_events")
    assert event["sources"] == ["grok", "seatgeek"] and event["source_count"] == 2 and event["confidence"] == "official"
    assert event["all_day"] is False and event["start_at"].astimezone(timezone(timedelta(hours=-6))).hour in (19, 20)      # SeatGeek's exact time wins
    grok_link = q(db, "SELECT seatall_event_id FROM events.grok_events")[0]["seatall_event_id"]
    sg_link = q(db, "SELECT seatall_event_id FROM events.seatgeek_events")[0]["seatall_event_id"]
    assert grok_link == sg_link == event["id"]


def test_repeating_days_collapse_into_one_event_and_every_day_row_links_to_it(db):
    cc = ChooseChicagoAdapter(delay=0)
    days = [cc_item(10 + d, "Fright at the Field", f"2026-11-0{d} 10:00:00", f"2026-11-0{d} 17:00:00", slug="museums-galleries-exhibitions") for d in (2, 3, 4)]
    land(db, cc, days)
    counts = compile_events.compile_source(db, cc, today=TODAY)
    assert counts["collapsed"] == 2 and counts["inserted"] == 1
    (event,) = q(db, "SELECT id, series_key FROM events.seatall_events")
    assert event["series_key"].startswith("cc-")
    assert {r["seatall_event_id"] for r in q(db, "SELECT seatall_event_id FROM events.chicago_events")} == {event["id"]}       # all 3 rows
    compile_events.compile_source(db, cc, today=TODAY + timedelta(days=1))                                                    # a day later: same row
    assert q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"] == 1


def test_rows_out_of_scope_or_over_stay_in_the_source_table_but_not_in_the_app_table(db):
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(1), sg_event(2, "Annual Rail Policy Summit", tax=("theater",)), sg_event(3, "Old show", local="2026-11-02T20:00:00")])
    counts = compile_events.compile_source(db, sg, today=date(2026, 11, 5))        # the 2nd Nov show is over by then
    assert (counts["inserted"], counts["out_of_scope"], counts["too_soon"]) == (1, 1, 1)
    assert q(db, "SELECT count(*) AS n FROM events.seatgeek_events")[0]["n"] == 3
    assert q(db, "SELECT count(*) AS n FROM events.seatgeek_events WHERE seatall_event_id IS NOT NULL")[0]["n"] == 1


def test_compile_all_rebuilds_every_source_without_a_network(db):
    sg, cc = SeatGeekAdapter(client_id="x"), ChooseChicagoAdapter(delay=0)
    land(db, sg, [sg_event(1)])
    land(db, cc, [cc_item(5, "Brunch pop-up", "2026-11-09 11:00:00", "2026-11-09 14:00:00", slug="festivals-fairs-special-events", cost="Free")])
    results = compile_events.compile_all(db, today=TODAY)
    assert set(results) == {"seatgeek", "choose_chicago", "grok", "luma", "muse"} and results["seatgeek"]["inserted"] == 1 and results["choose_chicago"]["inserted"] == 1
    assert q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"] == 2


def test_two_showings_on_one_day_are_one_event_at_the_earlier_time_and_a_second_compile_changes_nothing(db):
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(1, "The Book of Mormon", local="2026-11-08T13:00:00"), sg_event(2, "The Book of Mormon", local="2026-11-08T19:00:00"),
                  sg_event(3, "The Book of Mormon", local="2026-11-09T19:00:00")])
    first = compile_events.compile_source(db, sg, today=TODAY)
    assert first["inserted"] == 2 and first["same_day"] == 1 and first["out_of_scope"] == 0     # 8 Nov (both showings) and 9 Nov
    rows = q(db, "SELECT to_char(start_at at time zone 'America/Chicago', 'Mon DD HH24:MI') AS at FROM events.seatall_events ORDER BY start_at")
    assert [r["at"] for r in rows] == ["Nov 08 13:00", "Nov 09 19:00"]
    assert q(db, "SELECT count(DISTINCT seatall_event_id) AS n FROM events.seatgeek_events")[0]["n"] == 2                 # all 3 rows linked
    again = compile_events.compile_source(db, sg, today=TODAY)
    assert (again["inserted"], again["updated"]) == (0, 0)                              # stable: nothing flips back and forth


def test_an_event_compiled_alone_and_later_folded_into_a_series_leaves_no_stale_row(db):
    cc = ChooseChicagoAdapter(delay=0)
    land(db, cc, [cc_item(10, "Fright at the Field", "2026-11-02 10:00:00", "2026-11-02 17:00:00", slug="museums-galleries-exhibitions")])
    compile_events.compile_source(db, cc, today=TODAY)                           # one day only: a plain event
    land(db, cc, [cc_item(10 + d, "Fright at the Field", f"2026-11-0{d} 10:00:00", f"2026-11-0{d} 17:00:00", slug="museums-galleries-exhibitions") for d in (3, 4)])
    counts = compile_events.compile_source(db, cc, today=TODAY)                  # three days now: one series row
    assert counts["orphans_removed"] == 1
    (event,) = q(db, "SELECT series_key FROM events.seatall_events")
    assert event["series_key"].startswith("cc-")


def test_a_second_compile_waits_for_the_first_and_gives_up_after_the_wait(db):
    import threading
    from sqlalchemy.exc import OperationalError
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(1)])
    done = []

    with compile_events.compile_lock(db):                                           # a compile is running
        with pytest.raises(OperationalError, match="lock timeout"):
            with compile_events.compile_lock(db, wait_seconds=0.3):                 # another one gives up
                pass
        worker = threading.Thread(target=lambda: done.append(compile_events.compile_source(db, sg, today=TODAY)))
        worker.start()
        worker.join(timeout=0.5)
        assert worker.is_alive() and not done                                       # still waiting, not racing
    worker.join(timeout=10)
    assert done and done[0]["inserted"] == 1                                        # ran once the first finished


# --- Muse (M4): corroborated on its own, every v1 field, official once a listing agrees -----------------------

MUSE = {"id": "muse-1", "title": "Dubbie & Friends", "category": "music", "start_date": "2026-11-13",
        "starts_at": "2026-11-13T20:00:00-06:00", "ends_at": "2026-11-13T23:00:00-06:00", "venue": "House of Blues Chicago",
        "address": "329 N Dearborn St", "neighborhood": "River North", "lat": 41.8885, "lng": -87.6288,
        "price_text": "$15 GA", "is_free": False, "source_url": "https://www.instagram.com/p/dubbie/",
        "image_url": "https://images.example/dubbie.jpg", "summary": "A night of friends on one bill.", "source_platform": "instagram"}


def land_muse(db, *items, sender="muse"):
    store.save_source_rows(db, "muse_events", [muse_store.landing_row(sender, "", i) for i in items])


def test_a_muse_event_alone_is_corroborated_and_keeps_every_v1_field(db):
    land_muse(db, MUSE)
    compile_events.compile_source(db, MuseAdapter(), today=TODAY)

    (e,) = q(db, "SELECT * FROM events.seatall_events")
    assert (e["confidence"], e["sources"], e["category"]) == ("corroborated", ["muse"], "music")
    assert (e["address"], e["neighborhood"], e["lat"], e["lng"]) == ("329 N Dearborn St", "River North", 41.8885, -87.6288)
    assert (e["price_text"], e["is_free"], e["image_url"]) == ("$15 GA", False, "https://images.example/dubbie.jpg")
    assert e["summary"] == "A night of friends on one bill." and e["end_at"] - e["start_at"] == timedelta(hours=3)
    assert e["url"] == "https://www.instagram.com/p/dubbie/" and e["all_day"] is False


@pytest.mark.parametrize("sent, expected", [
    ("comedy_theatre", "comedy_theatre"),          # ours: kept as sent, whatever the title says
    ("other", "music"),                            # re-guessed from the title ("Jazz night")
    ("tech", "music"),                             # the text extractor's old labels too
    (None, "music"),
])
def test_a_muse_category_of_ours_is_kept_and_anything_else_is_guessed_from_the_title(db, sent, expected):
    land_muse(db, {**MUSE, "title": "Jazz night", "category": sent})
    compile_events.compile_source(db, MuseAdapter(), today=TODAY)
    assert q(db, "SELECT category FROM events.seatall_events")[0]["category"] == expected


def test_without_a_summary_the_card_says_where_it_was_shared(db):
    land_muse(db, {**MUSE, "summary": None})
    compile_events.compile_source(db, MuseAdapter(), today=TODAY)
    assert q(db, "SELECT summary FROM events.seatall_events")[0]["summary"] == "Shared from instagram"


def test_a_muse_event_that_seatgeek_also_lists_becomes_official(db):
    land_muse(db, MUSE)
    sg = SeatGeekAdapter(client_id="x")
    land(db, sg, [sg_event(7, "Dubbie & Friends")])
    compile_events.compile_source(db, MuseAdapter(), today=TODAY)
    compile_events.compile_source(db, sg, today=TODAY)

    (e,) = q(db, "SELECT * FROM events.seatall_events")
    assert (e["confidence"], e["sources"]) == ("official", ["muse", "seatgeek"])
    assert e["url"] == "https://seatgeek.com/e/7"                                     # the ticket seller's link wins


def test_a_grok_event_from_a_fans_x_post_alone_stays_unconfirmed(db):
    grok = GrokAdapter(api_key="x", handles=["HOBChicago"], tools=("x",))
    post = "https://x.com/SomeFan/status/2110489194246357262"                         # not one of our listed accounts
    land(db, grok, [{"title": "Dubbie & Friends", "category": "music", "start": "2026-11-13", "venue": "House of Blues Chicago",
                     "post_url": post, "link": post, "_cited": [post]}])
    compile_events.compile_source(db, grok, today=TODAY)
    assert q(db, "SELECT confidence FROM events.seatall_events")[0]["confidence"] == "unconfirmed"


def test_an_old_per_user_muse_row_becomes_corroborated_on_the_next_compile(db):
    land_muse(db, {k: v for k, v in MUSE.items() if k in ("title", "category", "start_date", "starts_at", "venue", "source_url")},
              sender="user_001")                                                          # the old format, from before one sender
    compile_events.compile_source(db, MuseAdapter(), today=TODAY)
    with db.begin() as c:
        c.execute(text("UPDATE events.seatall_events SET confidence = 'unconfirmed'"))   # how the earlier compile left it
    compile_events.compile_source(db, MuseAdapter(), today=TODAY)
    assert q(db, "SELECT confidence FROM events.seatall_events")[0]["confidence"] == "corroborated"
