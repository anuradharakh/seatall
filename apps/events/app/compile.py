"""Compile a source's landing rows into `seatall_events` (the table the app reads).

Reads every raw row of a source, maps each with the source's own `normalize` (the same code that ran at fetch time, so
there is one mapper per source), collapses repeats, drops what is over before tomorrow or out of scope, and upserts the
rest into `seatall_events` (merging with what other sources said about the same event). Each landing row gets the id of
the event it became in `seatall_event_id`. Nothing is fetched, so it is free and can be re-run whenever a rule changes.
"""

import os
from contextlib import contextmanager
from datetime import date, datetime

from sqlalchemy import Engine, text

from app import store
from app.sources.base import Window
from app.scope import earliest_day, reason_to_drop, too_soon

WIDE = Window(date(2000, 1, 1), date(2100, 1, 1))     # the fetch-time window already filtered the rows


LOCK_KEY = 7_204_001            # arbitrary, but the same for every process: one compile at a time


@contextmanager
def compile_lock(engine: Engine, wait_seconds: float | None = None):
    """Only one compile runs at a time, across processes (the Muse webhook and the ingest job both compile): a second one
    waits for the first, and gives up with an error after COMPILE_LOCK_WAIT_SECONDS (default 120) rather than hang."""
    wait = float(os.getenv("COMPILE_LOCK_WAIT_SECONDS", "120")) if wait_seconds is None else wait_seconds
    with engine.connect() as conn:
        conn.execute(text("SELECT set_config('lock_timeout', :ms, false)"), {"ms": f"{int(wait * 1000)}ms"})
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": LOCK_KEY})
        try:
            yield
        finally:
            conn.rollback()
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            conn.commit()


def compile_source(engine: Engine, adapter, now: datetime | None = None, today: date | None = None) -> dict:
    """Rebuild this source's share of `seatall_events`. Returns the counts."""
    with compile_lock(engine):
        return _compile_source(engine, adapter, now, today)


def _compile_source(engine: Engine, adapter, now: datetime | None, today: date | None) -> dict:
    earliest = earliest_day(now, today)
    table = store.SOURCE_TABLES[adapter.name]
    with engine.connect() as conn:
        rows = conn.execute(text(f"SELECT event_id, raw FROM events.{table} ORDER BY event_id")).all()
    mapped = [e for e in (adapter.normalize(raw, WIDE) for _, raw in rows) if e is not None]
    parsed = adapter.finalize(mapped) if hasattr(adapter, "finalize") else mapped          # e.g. daily repeats become one run
    upcoming = [e for e in parsed if not too_soon(e, earliest)]
    in_scope = [e for e in upcoming if reason_to_drop(e) is None]
    final, members_of, folded = _fold_same_day(in_scope)
    counts, ids = store.upsert_events_with_ids(engine, final)
    with engine.begin() as conn:                                                             # point each landing row at its event
        conn.execute(text(f"UPDATE events.{table} SET seatall_event_id = NULL WHERE seatall_event_id IS NOT NULL"))
        for event in final:
            conn.execute(text(f"UPDATE events.{table} SET seatall_event_id = :eid WHERE event_id = ANY(:members)"),
                         {"eid": ids[(event.source, event.source_id)], "members": members_of[event.source_id]})
    counts.update(collapsed=len(mapped) - len(parsed), same_day=folded, too_soon=len(parsed) - len(upcoming),
                  out_of_scope=len(upcoming) - len(in_scope), deleted_expired=store.delete_expired(engine, earliest), orphans_removed=store.delete_orphans(engine))
    return counts


def _fold_same_day(events: list) -> tuple[list, dict, int]:
    """Showings of one event on one day (same title, venue and local day: a matinee and an evening show) become one
    event at the earliest time, so a source's rows never overwrite each other. Returns (events, {source_id: [landing
    row ids it stands for]}, how many rows were folded in)."""
    groups: dict[str, list] = {}
    for event in events:
        groups.setdefault(event.key, []).append(event)
    final, members_of, folded = [], {}, 0
    for group in groups.values():
        group.sort(key=lambda e: (e.start_at, e.source_id))
        head = group[0]
        members_of[head.source_id] = [m for e in group for m in (e.raw.get("_members") or [e.source_id])]
        folded += len(group) - 1
        final.append(head)
    return final, members_of, folded


def adapters_for_compile() -> list:
    """Adapters used only for their `normalize` / `finalize` (no network, no keys needed), one per landing table in use."""
    from app.sources.choose_chicago import ChooseChicagoAdapter
    from app.sources.grok import GrokAdapter
    from app.sources.luma import LumaAdapter
    from app.sources.muse import MuseAdapter
    from app.sources.seatgeek import SeatGeekAdapter
    # Luma and Muse first (people's own finds), then the ticket sellers and listings, Grok last: the first source to land an event is
    # the one later sources are matched to (field values still follow store.FIELD_PRIORITY, not this order).
    return [LumaAdapter(), MuseAdapter(), SeatGeekAdapter(client_id="compile"), ChooseChicagoAdapter(delay=0), GrokAdapter(api_key="compile")]


def compile_all(engine: Engine, adapters: list | None = None, now: datetime | None = None, today: date | None = None) -> dict:
    """Compile every source from its landing rows: {source name: counts}. Free: nothing is fetched."""
    return {a.name: compile_source(engine, a, now=now, today=today) for a in (adapters or adapters_for_compile())}


def main() -> None:
    from app.db import get_engine
    for name, counts in compile_all(get_engine()).items():
        print(f"{name:15}", counts)


if __name__ == "__main__":
    main()
