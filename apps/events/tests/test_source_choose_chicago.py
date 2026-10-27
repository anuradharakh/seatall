"""The Choose Chicago adapter on responses shaped like the real events API (no network)."""

import urllib.error
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from app import ingest, store
from app.sources.base import Window
from app.sources.choose_chicago import ChooseChicagoAdapter, ChooseChicagoError, USER_AGENT, weeks

TODAY = date(2026, 10, 19)
WINDOW = Window(date(2026, 11, 1), date(2026, 11, 30))


def item(i=1, title="Dubbie &amp; Friends", start="2026-11-13 20:00:00", end="2026-11-13 23:00:00", slug="music-comedy", cost="", **over):
    base = {"id": i, "title": title, "slug": f"s{i}", "status": "publish", "is_virtual": False, "all_day": False, "timezone": "America/Chicago",
            "start_date": start, "end_date": end, "cost": cost, "url": f"https://www.choosechicago.com/event/s{i}/{start[:10]}/",
            "website": f"https://venue{i}.example/tickets", "image": {"url": "https://www.choosechicago.com/uploads/a.jpg"},
            "categories": [{"name": slug, "slug": slug}],
            "venue": {"venue": "Foundation Room", "address": "329 N Dearborn St", "city": "Chicago", "province": "IL", "zip": "60654"}}
    return {**base, **over}


def adapter(data=None, **kw):
    seen, sleeps = [], []

    def get(url, timeout=40):
        seen.append(url)
        if isinstance(data, Exception):
            raise data
        return data if data is not None else {"events": [item()], "total": 1}

    return ChooseChicagoAdapter(get=get, sleep=sleeps.append, **kw), seen, sleeps


def test_the_window_is_cut_into_weeks_one_request_each_with_a_20_second_pause_between():
    assert [(w.start.day, w.end.day) for w in weeks(WINDOW)] == [(1, 7), (8, 14), (15, 21), (22, 28), (29, 30)]
    cc, seen, sleeps = adapter()
    cc.fetch(WINDOW)
    assert len(seen) == 5 and sleeps == [20, 20, 20, 20]                       # no pause before the first request
    assert "start_date=2026-11-01" in seen[0] and "end_date=2026-11-07" in seen[0] and "per_page=50" in seen[0]
    assert "categories=music-comedy%2Ctheater-performing-arts" in seen[0] and "ical" not in seen[0]       # the iCal URLs are disallowed by robots.txt
    assert cc.last_usage["requests"] == 5 and cc.last_usage["returned"] == 1   # the fake returns the same event each week: kept once


def test_the_request_budget_is_capped_and_we_say_who_we_are():
    cc, seen, _ = adapter(max_requests=2)
    cc.fetch(Window(date(2026, 11, 1), date(2027, 3, 1)))
    assert len(seen) == 2 and "UChicago capstone" in USER_AGENT


def test_an_event_becomes_an_official_event_with_a_link_to_the_organizer_and_one_back_to_choose_chicago():
    cc, _, _ = adapter()
    e = cc.normalize(item(cost="$54.00"), WINDOW)
    assert (e.title, e.category, e.confidence, e.source) == ("Dubbie & Friends", "music", "official", "choose_chicago")
    assert (e.start_at.hour, e.end_at.hour, e.all_day, e.venue_name, e.address) == (20, 23, False, "Foundation Room", "329 N Dearborn St, Chicago")
    assert (e.price_text, e.price_min_cents, e.is_free) == ("$54.00", 5400, False)
    assert e.url == "https://venue1.example/tickets" and e.source_url.startswith("https://www.choosechicago.com/event/s1/")
    assert e.image_url == "https://www.choosechicago.com/uploads/a.jpg"


def test_free_is_read_from_the_cost_text_and_a_plain_http_website_falls_back_to_the_listing():
    cc, _, _ = adapter()
    free = cc.normalize(item(cost="Free", website="http://plain.example"), WINDOW)
    assert free.is_free is True and free.price_min_cents is None and free.url.startswith("https://www.choosechicago.com/event/")
    assert cc.normalize(item(cost=""), WINDOW).is_free is None                 # unknown stays unknown
    assert cc.normalize(item(cost="$10 - $25"), WINDOW).price_min_cents == 1000


def test_categories_come_from_the_site_and_comedy_is_told_apart_from_music():
    cc, _, _ = adapter()
    assert cc.normalize(item(slug="music-comedy"), WINDOW).category == "music"
    assert cc.normalize(item(title="Joey Diaz: Live Stand-Up", slug="music-comedy"), WINDOW).category == "comedy_theatre"
    for slug, expected in (("theater-performing-arts", "comedy_theatre"), ("festivals-fairs-special-events", "festival_celebration"),
                           ("sports-recreation", "sports"), ("museums-galleries-exhibitions", "arts_culture")):
        assert cc.normalize(item(slug=slug), WINDOW).category == expected
    multi = item(categories=[{"slug": "festivals-fairs-special-events"}, {"slug": "theater-performing-arts"}])
    assert cc.normalize(multi, WINDOW).category == "comedy_theatre"            # theatre outranks the generic festival label


@pytest.mark.parametrize("over", [{"status": "draft"}, {"is_virtual": True}, {"venue": {"venue": "Digital Event", "address": "NA", "city": "NA"}},
                                  {"start_date": "2026-12-05 20:00:00", "end_date": "2026-12-05 22:00:00"}, {"start_date": "nonsense"}, {"title": " "}])
def test_unpublished_virtual_out_of_window_and_broken_events_are_dropped(over):
    assert adapter()[0].normalize(item(**over), WINDOW) is None


def test_a_running_event_that_started_before_the_window_is_kept_and_odd_addresses_are_not_invented():
    cc, _, _ = adapter()
    running = cc.normalize(item(start="2026-10-01 10:00:00", end="2026-12-24 20:00:00", venue={"venue": "Daley Plaza", "address": "Chicago", "city": "Chicago"}), WINDOW)
    assert running is not None and running.address is None


def test_three_or_more_daily_repeats_collapse_into_one_running_event_with_a_stable_key():
    cc, _, _ = adapter()
    days = [cc.normalize(item(i, "Fright at the Field", f"2026-11-0{d} 10:00:00", f"2026-11-0{d} 17:00:00", slug="museums-galleries-exhibitions"), WINDOW) for i, d in enumerate((2, 3, 4), start=10)]
    other = [cc.normalize(item(20, "Nikki Glaser", "2026-11-13 19:00:00", "2026-11-13 22:00:00"), WINDOW),
             cc.normalize(item(21, "Nikki Glaser", "2026-11-14 19:00:00", "2026-11-14 22:00:00"), WINDOW)]
    out = cc.finalize(days + other)
    assert len(out) == 3                                                       # one running exhibit, two separate comedy nights (only 2 repeats)
    run = next(e for e in out if e.title == "Fright at the Field")
    assert (run.start_at.day, run.end_at.day, run.series_key[:3]) == (2, 4, "cc-") and run.source_id == run.series_key
    later = cc.finalize([e.model_copy(update={"start_at": e.start_at + timedelta(days=1)}) for e in days[1:]] + [days[0].model_copy(update={"start_at": days[0].start_at + timedelta(days=1)})])
    assert later[0].key == run.key                                             # the key does not depend on the first day, so a re-ingest updates the same row


def test_failures_are_clean_and_a_server_error_is_retried_once():
    for code in (403, 429, 404):
        with pytest.raises(ChooseChicagoError, match=str(code)):
            adapter(urllib.error.HTTPError("https://x", code, "x", {}, None))[0].fetch(WINDOW)
    with pytest.raises(ChooseChicagoError, match="TimeoutError"):
        adapter(TimeoutError())[0].fetch(WINDOW)
    calls, sleeps = [], []

    def flaky(url, timeout=40):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 503, "x", {}, None)
        return {"events": [], "total": 0}

    ChooseChicagoAdapter(get=flaky, sleep=sleeps.append, max_requests=1).fetch(WINDOW)
    assert len(calls) == 2 and sleeps == [20]


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def test_ingest_collapses_saves_and_a_second_run_updates_the_same_rows(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    events = [item(i, "Fright at the Field", f"2026-11-0{d} 10:00:00", f"2026-11-0{d} 17:00:00", slug="museums-galleries-exhibitions") for i, d in enumerate((2, 3, 4), start=10)]
    events += [item(30, "ZooLights", "2026-11-20 16:30:00", "2026-11-20 21:00:00", slug="festivals-fairs-special-events", cost="Free")]
    cc, _, _ = adapter({"events": events, "total": 4}, max_requests=1)
    result = ingest.run(db, cc, WINDOW, today=TODAY)
    assert (result["fetched"], result["collapsed"], result["inserted"]) == (4, 2, 2)
    with db.connect() as c:
        rows = c.execute(text("SELECT title, is_free, series_key IS NOT NULL AS series FROM events.seatall_events ORDER BY title")).all()
    assert rows == [("Fright at the Field", None, True), ("ZooLights", True, False)]
    again = ingest.run(db, adapter({"events": events, "total": 4}, max_requests=1)[0], WINDOW, today=TODAY)
    assert again["inserted"] == 0
