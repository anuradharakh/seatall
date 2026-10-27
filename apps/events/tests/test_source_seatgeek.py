"""The SeatGeek adapter on responses shaped like the real API (no network, no key)."""

import urllib.error
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import ingest, store
from app.sources.base import Window
from app.sources.seatgeek import SeatGeekAdapter, SeatGeekError
from app.events import Event

TODAY = date(2026, 10, 19)                                  # fixed, so the tests do not age
WINDOW = Window(date(2026, 11, 1), date(2026, 11, 30))
SECRET = "client-id-secret-value"


def event(i=1, title="Dubbie & Friends", local="2026-11-13T20:00:00", type_="concert", tax=("concert", "music"), **over):
    base = {"id": i, "title": title, "short_title": title, "type": type_, "status": "normal", "conditional": False,
            "date_tbd": False, "time_tbd": False, "datetime_tbd": False, "datetime_local": local, "popularity": 0.6, "score": 0.24,
            "url": f"https://seatgeek.com/e/{i}", "stats": {"lowest_price": 45},
            "taxonomies": [{"name": n} for n in tax], "performers": [{"name": "X", "image": "https://img.example/x.jpg"}],
            "venue": {"name": "House of Blues Chicago", "address": "329 N Dearborn St", "extended_address": "Chicago, IL 60654",
                      "timezone": "America/Chicago", "location": {"lat": 41.8885, "lon": -87.6288}}}
    return {**base, **over}


def adapter(data=None, **kw):
    seen = []

    def get(url, timeout=30):
        seen.append(url)
        if isinstance(data, Exception):
            raise data
        return data if data is not None else {"events": [event()], "meta": {"total": 719, "per_page": 50}}

    return SeatGeekAdapter(client_id=SECRET, get=get, sleep=lambda s: None, **kw), seen


def test_one_call_per_kind_asks_for_chicago_within_30_miles_in_the_window_most_popular_first():
    sg, seen = adapter(limit=500)
    sg.fetch(WINDOW)
    assert len(seen) == 5 and [u.split("taxonomies.name=")[1].split("&")[0] for u in seen] == ["concert", "music_festival", "comedy", "theater", "sports"]
    for part in ("lat=41.8781", "lon=-87.6298", "range=30mi", "datetime_local.gte=2026-11-01", "datetime_local.lte=2026-11-30T23%3A59%3A59",
                 "sort=score.desc", "per_page=100", f"client_id={SECRET}"):
        assert part in seen[0], part                                    # per_page is capped at 100


def test_the_same_event_returned_for_two_kinds_is_kept_once_and_usage_is_reported():
    sg, _ = adapter({"events": [event()], "meta": {"total": 719}})
    assert len(sg.fetch(WINDOW)) == 1                                   # the fake returns it for every kind
    assert sg.last_usage["returned"] == 1 and sg.last_usage["per_kind"] == 15 and set(sg.last_usage["total_matching_by_kind"]) == {"concert", "music_festival", "comedy", "theater", "sports"}


def test_a_normal_event_becomes_an_official_event_with_time_place_and_price():
    sg, _ = adapter()
    e = sg.normalize(sg.fetch(WINDOW)[0], WINDOW)
    assert (e.title, e.category, e.confidence, e.source, e.source_id) == ("Dubbie & Friends", "music", "official", "seatgeek", "1")
    assert (e.start_at.hour, e.start_at.minute, e.all_day, e.timezone) == (20, 0, False, "America/Chicago")
    assert (e.venue_name, e.address, e.lat, e.lng) == ("House of Blues Chicago", "329 N Dearborn St, Chicago, IL 60654", 41.8885, -87.6288)
    assert (e.price_text, e.price_min_cents, e.is_free) == ("from $45", 4500, None)
    assert e.url == e.source_url == "https://seatgeek.com/e/1" and e.image_url == "https://img.example/x.jpg"
    assert SECRET not in str(e.raw)


def test_city_suffix_is_removed_and_categories_come_from_taxonomies():
    sg, _ = adapter()
    broadway = sg.normalize(event(2, "Broadway In Chicago - Chicago", type_="theater", tax=("theater",)), WINDOW)
    assert broadway.title == "Broadway In Chicago" and broadway.category == "comedy_theatre"
    cases = {("sports", "soccer"): "sports", ("comedy",): "comedy_theatre", ("music_festival",): "music", ("entertainment",): "arts_culture", ("family",): "family"}
    for tax, expected in cases.items():
        assert sg.normalize(event(3, "A show", tax=tax), WINDOW).category == expected, tax
    assert sg.normalize(event(4, "Mystery", type_="unknown_type", tax=("nothing",)), WINDOW).category == "other"


def test_unknown_times_become_all_day_and_price_is_optional():
    sg, _ = adapter()
    e = sg.normalize(event(5, time_tbd=True, stats={}, datetime_local="2026-11-07T03:30:00"), WINDOW)
    assert e.all_day is True and e.price_text is None and e.price_min_cents is None
    assert (e.start_at.hour, e.start_at.minute) == (0, 0)               # the placeholder time is not kept


@pytest.mark.parametrize("over", [{"status": "postponed"}, {"status": "canceled"}, {"conditional": True}, {"date_tbd": True},
                                  {"datetime_local": "2026-12-05T20:00:00"}, {"datetime_local": "not a date"}, {"url": "http://plain.example/e"}, {"title": " "}])
def test_events_that_cannot_be_trusted_or_are_out_of_window_are_dropped(over):
    sg, _ = adapter()
    assert sg.normalize(event(6, **over), WINDOW) is None


def test_failures_are_clean_and_never_contain_the_key_or_the_url():
    for code, message in ((403, "check the client id"), (429, "429"), (404, "404")):
        http = urllib.error.HTTPError(f"https://api.seatgeek.com/2/events?client_id={SECRET}", code, "x", {}, None)
        with pytest.raises(SeatGeekError) as err:
            adapter(http)[0].fetch(WINDOW)
        assert message in str(err.value) and SECRET not in str(err.value) and "http" not in str(err.value)
    with pytest.raises(SeatGeekError, match="TimeoutError"):
        adapter(TimeoutError())[0].fetch(WINDOW)


def test_a_server_error_is_retried_once_and_a_429_is_not():
    calls = []

    def flaky(url, timeout=30):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 503, "x", {}, None)
        return {"events": [event()], "meta": {}}

    sg = SeatGeekAdapter(client_id=SECRET, get=flaky, sleep=lambda s: None)
    assert len(sg.fetch(WINDOW)) == 1 and len(calls) == 6              # five kinds, plus the one retry of the first
    calls.clear()

    def limited(url, timeout=30):
        calls.append(1)
        raise urllib.error.HTTPError(url, 429, "x", {}, None)

    with pytest.raises(SeatGeekError):
        SeatGeekAdapter(client_id=SECRET, get=limited, sleep=lambda s: None).fetch(WINDOW)
    assert len(calls) == 1


def test_the_client_id_comes_from_secrets_when_not_given(monkeypatch):
    monkeypatch.setenv("SEATGEEK_CLIENT_ID", "from-env")
    seen = []
    SeatGeekAdapter(get=lambda url, timeout=30: seen.append(url) or {"events": []}).fetch(WINDOW)
    assert "client_id=from-env" in seen[0]
    monkeypatch.delenv("SEATGEEK_CLIENT_ID")
    with pytest.raises(SeatGeekError, match="not set"):
        SeatGeekAdapter(get=lambda *a, **k: {}).fetch(WINDOW)


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def test_ingest_saves_them_and_a_grok_duplicate_merges_into_one_event(db):
    chi = timezone(timedelta(hours=-6))
    grok_version = Event(title="Dubbie & Friends", category="music", start_at=datetime(2026, 11, 13, tzinfo=chi), all_day=True,
                         venue_name="House of Blues Chicago", url="https://auravisprod.org/shows/dubbie-and-friends", confidence="official",
                         summary="Hip-hop, Afrobeats and R&B night", source="grok", source_id="g1")
    store.upsert_events(db, [grok_version])
    sg, _ = adapter({"events": [event(), event(2, "Saturday Night Comedy", local="2026-11-14T21:00:00", tax=("comedy",))], "meta": {"total": 2}})
    result = ingest.run(db, sg, WINDOW, today=TODAY)
    assert result["fetched"] == 2 and result["inserted"] == 1 and result["updated"] == 1 and result["cost_usd"] == 0.0
    with db.connect() as c:
        rows = c.execute(text("SELECT title, all_day, extract(hour from start_at at time zone 'America/Chicago') AS hour, summary, url, "
                              "(SELECT count(*) FROM events.event_sources s WHERE s.event_id = e.id) AS sources FROM events.seatall_events e ORDER BY start_at")).mappings().all()
    dubbie = next(r for r in rows if r["title"] == "Dubbie & Friends")
    assert (dubbie["all_day"], dubbie["hour"], dubbie["sources"]) == (False, 20, 2)       # SeatGeek wins the time; both sources are kept
    assert dubbie["summary"] == "Hip-hop, Afrobeats and R&B night" and dubbie["url"] == "https://seatgeek.com/e/1"
