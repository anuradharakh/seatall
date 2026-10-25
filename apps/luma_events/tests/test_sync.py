"""scripts/sync.py and app/store.py against real Postgres (schema luma in seatall_test).

Luma is replaced by the recorded fixtures: the fake client filters them on start time
the way Luma's `after`/`before` do, so each window gets its own events.
"""

import asyncio
import copy
import json
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.types import TextContent
from sqlalchemy import text

from app.errors import LumaNotAuthorized
from scripts.sync import sync, windows

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 10, 21)        # when the fixtures were captured
DAYS = 15                         # 3 windows: Oct 21-27, Oct 28-Nov 3, Nov 4


def fixture_body(name: str) -> dict:
    saved = json.loads((FIXTURES / f"luma_search_{name}.json").read_text(encoding="utf-8"))
    return json.loads(saved["content"][0]["text"])


BODIES = {name: fixture_body(name) for name in ("food", "jazz", "tech")}
ALL_IDS = {e["api_id"] for body in BODIES.values() for e in body["entries"]}


def as_result(body: dict | None, error: str | None = None):
    """Stand-in for fastmcp's CallToolResult."""
    return SimpleNamespace(is_error=error is not None,
                           content=[TextContent(type="text", text=error or json.dumps(body))])


class FakeLuma:
    def __init__(self, bodies: dict, failing: set[str] = frozenset()):
        self.bodies, self.failing, self.calls = bodies, failing, []

    async def call_tool(self, name, args, raise_on_error=False):
        self.calls.append(args)
        if args["query"] in self.failing:
            return as_result(None, error="Luma is having a bad day")
        body = copy.deepcopy(self.bodies.get(args["query"], {"entries": []}))
        body["entries"] = [e for e in body["entries"]
                           if args["after"] <= e["start_at"][:19] + "Z" <= args["before"]]
        return as_result(body)

    def opener(self):
        @asynccontextmanager
        async def open_client():
            yield self, None
        return open_client


def run(luma: FakeLuma, engine, queries=("food", "jazz", "tech"), today=TODAY, days=DAYS) -> dict:
    return asyncio.run(sync(list(queries), today=today, days=days, pause=0,
                            open_client=luma.opener(), engine=engine))


def rows(engine, sql: str, **params) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def event(engine, event_id: str) -> dict:
    return rows(engine, "SELECT * FROM luma.events WHERE event_id = :id", id=event_id)[0]


def count(engine) -> int:
    return rows(engine, "SELECT count(*) AS n FROM luma.events")[0]["n"]


# --- windows (no database) -----------------------------------------------------

def test_windows_cover_the_days_once_in_weeks():
    assert windows(date(2026, 10, 25), 30, 7) == [
        (date(2026, 10, 25), date(2026, 10, 31)), (date(2026, 11, 1), date(2026, 11, 7)),
        (date(2026, 11, 8), date(2026, 11, 14)), (date(2026, 11, 15), date(2026, 11, 21)),
        (date(2026, 11, 22), date(2026, 11, 23)),
    ]


# --- a sync run ----------------------------------------------------------------

def test_sync_searches_every_query_in_every_window_and_saves_each_event_once(empty_luma):
    luma = FakeLuma(BODIES)
    summary = run(luma, empty_luma)

    assert len(luma.calls) == 9 and {c["location"] for c in luma.calls} == {"Chicago"}
    assert summary["status"] == "ok"
    assert (summary["calls"], summary["failed_calls"]) == (9, 0)
    assert summary["events_seen"] == summary["events_new"] == len(ALL_IDS) == 23
    saved = rows(empty_luma, "SELECT event_id, last_run_id FROM luma.events")
    assert {r["event_id"] for r in saved} == ALL_IDS
    assert all(r["last_run_id"] == summary["run_id"] for r in saved)
    assert event(empty_luma, "evt-kOMj2YMN7HUirpl")["queries"] == ["jazz"]

    [sync_run] = rows(empty_luma, "SELECT * FROM luma.sync_runs")
    assert sync_run["status"] == "ok" and sync_run["finished_at"] is not None
    assert sync_run["city"] == "Chicago" and sync_run["queries"] == ["food", "jazz", "tech"]
    assert (sync_run["window_start"], sync_run["window_end"]) == (
        datetime.fromisoformat("2026-10-21T00:00:00+00:00"), datetime.fromisoformat("2026-11-05T00:00:00+00:00"))


def test_stored_event_matches_the_normalized_fields_and_keeps_the_raw_entry(empty_luma):
    run(FakeLuma(BODIES), empty_luma)
    e = event(empty_luma, "evt-kOMj2YMN7HUirpl")
    assert e["venue_name"] == "Parallel Play"
    assert e["google_place_id"] == "ChIJRSGAJXgtDogRpPLKeJyO4Vk"
    assert (e["lat"], e["lng"]) == (41.8965058, -87.6964375)
    assert e["start_at"] == datetime.fromisoformat("2026-10-25T21:00:00+00:00")
    assert e["raw"]["api_id"] == "evt-kOMj2YMN7HUirpl"


def test_a_hidden_address_stays_hidden_in_the_database(empty_luma):
    run(FakeLuma(BODIES), empty_luma)
    e = event(empty_luma, "evt-z5O7DRUhYkA0q5s")
    assert e["address_hidden"] and e["address"] is None and e["lat"] is None and e["lng"] is None


def test_a_second_sync_updates_instead_of_duplicating(empty_luma):
    first = run(FakeLuma(BODIES), empty_luma)
    before = event(empty_luma, "evt-mMHNUJQH5me8M1H")

    changed = copy.deepcopy(BODIES)
    entry = next(e for e in changed["jazz"]["entries"] if e["api_id"] == "evt-mMHNUJQH5me8M1H")
    entry["guest_count"] = 40
    entry["ticket_info"]["is_sold_out"] = True
    changed["food"]["entries"].append(copy.deepcopy(entry))      # now food finds it too
    second = run(FakeLuma(changed), empty_luma)

    assert second["status"] == "ok" and second["events_new"] == 0
    assert count(empty_luma) == 23
    after = event(empty_luma, "evt-mMHNUJQH5me8M1H")
    assert (after["guest_count"], after["sold_out"]) == (40, True)
    assert after["queries"] == ["food", "jazz"]
    assert after["first_seen_at"] == before["first_seen_at"]
    assert after["last_seen_at"] > before["last_seen_at"]
    assert after["last_run_id"] == second["run_id"] != first["run_id"]


def test_events_a_later_sync_does_not_find_are_kept_for_history(empty_luma):
    run(FakeLuma(BODIES), empty_luma)
    later = run(FakeLuma({}), empty_luma, today=date(2026, 11, 10))
    assert later["status"] == "ok" and later["events_seen"] == 0
    assert count(empty_luma) == 23


# --- failures ------------------------------------------------------------------

def test_some_failed_searches_make_a_partial_run_and_keep_the_rest(empty_luma):
    summary = run(FakeLuma(BODIES, failing={"tech"}), empty_luma)
    assert summary["status"] == "partial"
    assert (summary["calls"], summary["failed_calls"]) == (9, 3)
    tech = {e["api_id"] for e in BODIES["tech"]["entries"]}
    assert {r["event_id"] for r in rows(empty_luma, "SELECT event_id FROM luma.events")} == ALL_IDS - tech
    assert rows(empty_luma, "SELECT status, failed_calls FROM luma.sync_runs") == [
        {"status": "partial", "failed_calls": 3}]


def test_every_search_failing_is_a_failed_run(empty_luma):
    summary = run(FakeLuma(BODIES, failing={"food", "jazz", "tech"}), empty_luma)
    assert summary["status"] == "failed" and summary["events_seen"] == 0


def test_not_signed_in_is_recorded_as_a_failed_run(empty_luma):
    @asynccontextmanager
    async def not_signed_in():
        raise LumaNotAuthorized()
        yield

    with pytest.raises(LumaNotAuthorized):
        asyncio.run(sync(["food"], today=TODAY, days=DAYS, pause=0, open_client=not_signed_in, engine=empty_luma))
    [sync_run] = rows(empty_luma, "SELECT status, error, finished_at FROM luma.sync_runs")
    assert sync_run["status"] == "failed" and sync_run["finished_at"] is not None
    assert "scripts.authorize" in sync_run["error"]


# --- the schema -----------------------------------------------------------------

def test_the_luma_role_owns_its_schema_and_cannot_create_in_public(luma_db):
    [r] = rows(luma_db, """
        SELECT pg_get_userbyid(n.nspowner) AS owner,
               has_schema_privilege('luma_app', 'public', 'CREATE') AS public_create
          FROM pg_namespace n WHERE n.nspname = 'luma'
    """)
    assert r == {"owner": "luma_app", "public_create": False}
