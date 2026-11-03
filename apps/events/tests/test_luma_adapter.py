"""The Luma source through our pipeline: fetch (fake Luma, recorded responses), normalize, land, compile.

Alberto's recorded Luma results (tests/fixtures/luma_search_*.json) stand in for Luma; the fake client filters them on
start time the way Luma's `after`/`before` do, so each weekly window gets its own events.
"""

import copy
import json
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.types import TextContent
from sqlalchemy import text

from app import compile as compile_events
from app import ingest, store
from app.landing import COLUMNS
from app.sources.base import Window
from app.sources.luma import LumaAdapter, windows
from app.sources.luma.errors import LumaToolError

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 10, 21)                                       # when the fixtures were captured
WINDOW = Window(date(2026, 10, 21), date(2026, 11, 4))           # 15 days = 3 weekly windows


def body(name: str) -> dict:
    saved = json.loads((FIXTURES / f"luma_search_{name}.json").read_text(encoding="utf-8"))
    return json.loads(saved["content"][0]["text"])


BODIES = {name: body(name) for name in ("food", "jazz", "tech")}
ALL_IDS = {e["api_id"] for b in BODIES.values() for e in b["entries"]}


def as_result(payload, error=None):
    return SimpleNamespace(is_error=error is not None, content=[TextContent(type="text", text=error or json.dumps(payload))])


class FakeLuma:
    def __init__(self, bodies, failing=frozenset()):
        self.bodies, self.failing, self.calls = bodies, failing, []

    async def call_tool(self, name, args, raise_on_error=False):
        self.calls.append(args)
        if args["query"] in self.failing:
            return as_result(None, error="Luma is having a bad day")
        data = copy.deepcopy(self.bodies.get(args["query"], {"entries": []}))
        data["entries"] = [e for e in data["entries"] if args["after"] <= e["start_at"][:19] + "Z" <= args["before"]]
        return as_result(data)

    def opener(self):
        @asynccontextmanager
        async def open_client():
            yield self, None
        return open_client


def adapter(luma, queries=("food", "jazz", "tech")):
    return LumaAdapter(queries=list(queries), pause=0, open_client=luma.opener())


def test_windows_cover_the_days_once_in_weeks():
    assert windows(date(2026, 10, 25), 30, 7) == [
        (date(2026, 10, 25), date(2026, 10, 31)), (date(2026, 11, 1), date(2026, 11, 7)),
        (date(2026, 11, 8), date(2026, 11, 14)), (date(2026, 11, 15), date(2026, 11, 21)), (date(2026, 11, 22), date(2026, 11, 23))]


def test_fetch_searches_every_query_in_every_window_and_keeps_each_event_once_with_its_queries():
    luma = FakeLuma(BODIES)
    items = adapter(luma).fetch(WINDOW)
    assert len(luma.calls) == 9 and {c["location"] for c in luma.calls} == {"Chicago"}
    assert {i["api_id"] for i in items} == ALL_IDS and len(items) == len(ALL_IDS) == 23
    jazz = next(i for i in items if i["api_id"] == "evt-kOMj2YMN7HUirpl")
    assert jazz["_queries"] == ["jazz"]


def test_a_failing_query_is_partial_and_all_failing_is_an_error():
    partial = adapter(FakeLuma(BODIES, failing={"food"}))
    items = partial.fetch(WINDOW)
    assert partial.last_usage["failed_calls"] == 3 and partial.last_usage["calls"] == 9
    assert all("food" not in i["_queries"] for i in items) and items
    with pytest.raises(LumaToolError, match="Every Luma search failed"):
        adapter(FakeLuma(BODIES, failing={"food", "jazz", "tech"})).fetch(WINDOW)


def test_a_raw_entry_becomes_an_official_event_with_the_category_its_title_names_else_the_query_that_found_it():
    luma = adapter(FakeLuma(BODIES))
    items = {i["api_id"]: i for i in luma.fetch(WINDOW)}
    event = luma.normalize(items["evt-kOMj2YMN7HUirpl"], WINDOW)                              # "Spoonerism Chicago Popup", found by jazz
    assert (event.source, event.confidence, event.category) == ("luma", "official", "food_drink")
    assert event.url.startswith("https://luma.com/") and event.source_id == "evt-kOMj2YMN7HUirpl" and event.source_url == event.url
    assert luma.normalize(items["evt-mMHNUJQH5me8M1H"], WINDOW).category == "music"         # a title with no category words
    techs = [i for i in items.values() if i["_queries"] == ["tech"]]
    assert techs and all(luma.normalize(t, WINDOW).category == "other" for t in techs)         # dropped later by the scope filter


def test_hidden_addresses_stay_hidden_and_online_or_out_of_window_events_are_dropped():
    luma = adapter(FakeLuma(BODIES))
    items = luma.fetch(WINDOW)
    hidden = [i for i in items if (i.get("geo_address_info") or {}).get("mode") == "obfuscated"]
    for raw in hidden:
        event = luma.normalize(raw, WINDOW)
        assert event is None or (event.lat is None and event.lng is None and event.address is None)
    sample = copy.deepcopy(items[0])
    online = {**sample, "location_type": "online"}
    assert luma.normalize(online, WINDOW) is None
    assert luma.normalize(sample, Window(date(2030, 1, 1), date(2030, 1, 31))) is None


def test_the_landing_row_fits_the_luma_table_and_keeps_the_queries_and_raw_entry():
    luma = adapter(FakeLuma(BODIES))
    item = next(i for i in luma.fetch(WINDOW) if i["api_id"] == "evt-kOMj2YMN7HUirpl")
    row = luma.landing_row(item, luma.normalize(item, WINDOW))
    assert set(row) <= set(COLUMNS["luma_events"]) and row["event_id"] == "evt-kOMj2YMN7HUirpl"
    assert row["queries"] == ["jazz"] and row["raw"]["api_id"] == "evt-kOMj2YMN7HUirpl"


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def q(db, sql, **params):
    with db.connect() as c:
        return c.execute(text(sql), params).mappings().all()


def test_ingest_lands_every_luma_event_compiles_the_in_scope_ones_and_records_the_run(db):
    luma = adapter(FakeLuma(BODIES))
    result = ingest.run(db, luma, WINDOW, today=TODAY)
    landed = q(db, "SELECT count(*) AS n FROM events.luma_events")[0]["n"]
    assert result["fetched"] == 23 and landed == result["landed_new"] and landed > 0
    compiled = q(db, "SELECT count(*) AS n FROM events.seatall_events")[0]["n"]
    assert compiled == result["inserted"] > 0 and result["out_of_scope"] >= 1                 # the tech events stay landed, not compiled
    run = q(db, "SELECT source, status, calls, failed_calls, fetched FROM events.ingest_runs")[0]
    assert (run["source"], run["status"], run["calls"], run["failed_calls"], run["fetched"]) == ("luma", "ok", 9, 0, 23)
    linked = q(db, "SELECT count(*) AS n FROM events.luma_events WHERE seatall_event_id IS NOT NULL")[0]["n"]
    assert linked == compiled
    assert q(db, "SELECT count(*) AS n FROM events.seatall_events WHERE sources = ARRAY['luma']")[0]["n"] == compiled
    again = compile_events.compile_source(db, luma, today=TODAY)                              # a free rebuild changes nothing
    assert (again["inserted"], again["updated"]) == (0, 0)


def test_a_partly_failed_sweep_is_recorded_as_partial(db):
    ingest.run(db, adapter(FakeLuma(BODIES, failing={"jazz"})), WINDOW, today=TODAY)
    run = q(db, "SELECT status, calls, failed_calls FROM events.ingest_runs")[0]
    assert (run["status"], run["calls"], run["failed_calls"]) == ("partial", 9, 3)


def test_a_second_fetch_updates_the_row_and_unions_the_queries(db):
    first = FakeLuma({"jazz": BODIES["jazz"]})
    ingest.run(db, adapter(first, queries=("jazz",)), WINDOW, today=TODAY)
    second = FakeLuma({"jazz": BODIES["jazz"], "food": {"entries": BODIES["jazz"]["entries"][:1]}})
    ingest.run(db, adapter(second, queries=("jazz", "food")), WINDOW, today=TODAY)
    row = q(db, "SELECT queries, first_seen_at <= last_seen_at AS ordered FROM events.luma_events WHERE event_id = :i",
            i=BODIES["jazz"]["entries"][0]["api_id"])[0]
    assert row["queries"] == ["food", "jazz"] and row["ordered"] is True
