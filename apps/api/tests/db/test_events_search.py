"""search_events against the real `events` schema (built by apps/events' migrations in seatall_test) as the read-only role."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, text

from app.services import events_search

CHI = ZoneInfo("America/Chicago")
TODAY = date(2026, 11, 2)


@pytest.fixture(scope="module")
def engines(test_db_url):
    admin = create_engine(test_db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    with admin.connect() as c:
        if c.execute(text("SELECT to_regclass('events.seatall_events')")).scalar() is None:
            pytest.skip("events schema not in seatall_test: run `make test-events` once")
        has_role = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'events_reader'")).first()
    if not has_role:
        pytest.skip("events_reader role missing: run `make test-events` once")
    reader = create_engine("postgresql+psycopg://events_reader:events_reader@localhost:5432/seatall_test")
    yield admin, reader
    reader.dispose()
    admin.dispose()


@pytest.fixture
def events(engines):
    admin, reader = engines
    with admin.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))

    def add(title, days=3, hour=20, category="music", venue="Green Mill", confidence="official", **over):
        start = datetime.combine(TODAY + timedelta(days=days), datetime.min.time(), tzinfo=CHI).replace(hour=hour)
        row = {"dedupe_key": f"{title}|{venue}|{days}", "title": title, "category": category, "start_at": start, "venue_name": venue,
               "url": "https://example.com/e", "confidence": confidence, "sources": ["seatgeek"], "source_count": 1, **over}
        with admin.begin() as c:
            c.execute(text(f"INSERT INTO events.seatall_events ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})"), row)

    add.admin = admin
    yield add, reader
    with admin.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))


def run(reader, **kw):
    return events_search.search(today=TODAY, engine=reader, embed=lambda words: None, **kw)


def test_the_window_never_starts_before_tomorrow_and_defaults_to_two_weeks():
    assert events_search.window(None, None, TODAY) == (TODAY + timedelta(days=1), TODAY + timedelta(days=14))
    assert events_search.window(TODAY - timedelta(days=5), None, TODAY)[0] == TODAY + timedelta(days=1)
    assert events_search.window(TODAY + timedelta(days=2), TODAY + timedelta(days=400), TODAY)[1] == TODAY + timedelta(days=92)


def test_finds_events_in_the_window_with_a_readable_time_and_the_source(events):
    add, reader = events
    add("Jazz night", days=3, hour=20, summary="Live jazz")
    add("Too far off", days=40)
    add("Over today", days=0)
    out = run(reader)
    assert [e["title"] for e in out["events"]] == ["Jazz night"]
    e = out["events"][0]
    assert e["when"] == "Thu Nov 5, 8:00 PM" and e["listed_by"] == ["SeatGeek"] and e["confirmed"] is True and e["link"].startswith("https://")


def test_free_category_keyword_and_area_narrow_the_list(events):
    add, reader = events
    add("Free pizza trivia", category="social", is_free=True, venue="Beat Kitchen", neighborhood="Roscoe Village")
    add("Paid concert", category="music", is_free=False, price_text="$40", venue="Metro", neighborhood="Wrigleyville")
    assert [e["title"] for e in run(reader, free_only=True)["events"]] == ["Free pizza trivia"]
    assert [e["title"] for e in run(reader, categories=["music", "bogus"])["events"]] == ["Paid concert"]
    assert [e["title"] for e in run(reader, keywords="pizza")["events"]][0] == "Free pizza trivia"
    assert [e["title"] for e in run(reader, area="Wrigley")["events"]] == ["Paid concert"]
    assert run(reader, free_only=True)["events"][0]["price"] == "Free"


def test_an_area_with_nothing_falls_back_to_all_of_chicago_and_says_so(events):
    add, reader = events
    add("Paid concert", venue="Metro", neighborhood="Wrigleyville")
    out = run(reader, area="Hyde Park")
    assert [e["title"] for e in out["events"]] == ["Paid concert"] and "Hyde Park" in out["notes"][0]


def test_an_unconfirmed_event_is_shown_but_marked_with_a_caution(events):
    add, reader = events
    add("Pop-up from an X post", confidence="unconfirmed", sources=["grok"], venue="Somewhere")
    (e,) = run(reader)["events"]
    assert e["confirmed"] is False and "unconfirmed" in e["caution"] and e["listed_by"] == ["a post on X"]


def test_a_muse_event_alone_is_corroborated_so_it_shows_without_a_caution(events):
    add, reader = events
    add("Jazz from Muse", confidence="corroborated", sources=["muse"], venue="Green Mill")
    (e,) = run(reader)["events"]
    assert e["confirmed"] is True and "caution" not in e and e["listed_by"] == ["a friend's saved post"]


def test_a_run_of_days_and_a_busy_venue_do_not_flood_the_answer(events):
    add, reader = events
    for day in (1, 2, 3):
        add("Exhibit", days=day, series_key="s1", venue="Museum", dedupe_key=f"x{day}")
    for i in range(4):
        add(f"Show {i}", venue="Metro", days=4 + i)
    titles = [e["title"] for e in run(reader)["events"]]
    assert titles.count("Exhibit") == 1 and sum(t.startswith("Show") for t in titles) == 2


def test_a_mood_ranks_by_meaning_and_a_failed_embedding_falls_back_to_keywords(events):
    add, reader = events
    add("Candlelit jazz and wine", summary="cozy romantic", venue="A")
    add("Metal mosh pit", summary="loud", venue="B")
    one_hot = lambda i: [1.0 if k == i else 0.0 for k in range(768)]
    with add.admin.begin() as c:
        for title, vec in {"Candlelit jazz and wine": one_hot(0), "Metal mosh pit": one_hot(1)}.items():
            c.execute(text("UPDATE events.seatall_events SET embedding = CAST(:v AS public.vector), embedding_model = 'm', embedding_hash = 'h', "
                           "embedded_at = now() WHERE title = :t"), {"v": events_search._vector_literal(vec), "t": title})
    out = events_search.search(today=TODAY, engine=reader, mood="cozy date night", embed=lambda words: one_hot(0))
    assert [e["title"] for e in out["events"]] == ["Candlelit jazz and wine", "Metal mosh pit"]
    fallback = events_search.search(today=TODAY, engine=reader, mood="cozy", embed=lambda words: None)
    assert "keywords" in fallback["notes"][0]


def test_the_tool_returns_a_status_and_never_raises_on_bad_dates_or_an_unreachable_table(monkeypatch):
    from app.agents import tools
    tool = next(t for t in tools.ALL_TOOLS if t.name == "search_events")
    assert tool.func(date_from="next friday")["status"] == "bad_dates"

    def down(**kw):
        raise events_search.EventsUnavailable("The events list isn't reachable right now.")
    monkeypatch.setattr(events_search, "search", down)
    out = tool.func(date_from="2026-11-06")
    assert out["status"] == "events_unavailable" and out["events"] == []


def test_a_month_long_exhibit_does_not_push_out_a_one_night_event(events):
    add, reader = events
    add("Month-long exhibit", days=-3, end_at=datetime.combine(TODAY + timedelta(days=30), datetime.min.time(), tzinfo=CHI),
        is_free=True, venue="Museum", dedupe_key="long")
    add("Free one-night show", days=2, is_free=True, venue="Club", dedupe_key="night")
    assert [e["title"] for e in run(reader)["events"]][0] == "Free one-night show"
    assert "Month-long exhibit" in [e["title"] for e in run(reader)["events"]]                   # still offered
    named = [e["title"] for e in run(reader, keywords="exhibit")["events"]]
    assert named[0] == "Month-long exhibit"                                                      # and first when asked for by name


def test_a_run_that_is_already_open_reads_open_now_not_a_past_start_date(events):
    add, reader = events
    add("Month-long exhibit", days=-3, end_at=datetime.combine(TODAY + timedelta(days=30), datetime.min.time(), tzinfo=CHI), venue="Museum", dedupe_key="long")
    (e,) = run(reader)["events"]
    assert e["ongoing"] is True and e["until"] == "Dec 2"
    assert e["when"] == "Open now, through Dec 2 (open on several days)"
    soon = events_search.when_text(datetime(2026, 11, 20, 18, tzinfo=CHI), datetime(2026, 11, 29, 18, tzinfo=CHI), False, "America/Chicago",
                                   now=datetime(2026, 11, 2, tzinfo=CHI))
    assert soon == "Fri Nov 20 to Nov 29 (open on several days)"                    # not open yet: the opening day is the news
    assert events_search.when_text(datetime(2026, 11, 5, 20, tzinfo=CHI), None, False, "America/Chicago") == "Thu Nov 5, 8:00 PM"
