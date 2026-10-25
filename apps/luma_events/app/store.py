"""Stored Luma events in Postgres (schema `luma`).

* An event is one row per Luma `event_id`: a later search updates it (guests, sold out,
  spots left, price can change) and adds its query to `queries`; it never duplicates.
* `first_seen_at` is set once; `last_seen_at` and `last_run_id` say when a sync last found it.
  An event a sync didn't find is kept: Luma's ranking is loose, so missing isn't cancelled.
* Past events are kept for history. Readers use `start_at` for "upcoming" and
  `last_seen_at` for "still listed".
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Engine, text

from app.db import get_engine
from app.schemas import LumaEvent

# The LumaEvent fields stored as columns (`source` is always "luma", so it isn't stored).
COLUMNS = [name for name in LumaEvent.model_fields if name != "source"]
_UPDATED = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS if c != "event_id")

UPSERT = text(f"""
    INSERT INTO luma.events ({", ".join(COLUMNS)}, queries, raw, last_run_id)
    VALUES ({", ".join(f":{c}" for c in COLUMNS)}, CAST(:queries AS text[]), CAST(:raw AS jsonb), :run_id)
    ON CONFLICT (event_id) DO UPDATE SET
        {_UPDATED},
        queries = ARRAY(SELECT DISTINCT q FROM unnest(luma.events.queries || EXCLUDED.queries) AS q ORDER BY q),
        raw = EXCLUDED.raw,
        last_seen_at = now(),
        last_run_id = EXCLUDED.last_run_id
    RETURNING (xmax = 0) AS inserted
""")


def _engine(engine: Engine | None) -> Engine:
    return engine or get_engine()


def start_run(*, city: str, window_start: datetime, window_end: datetime, queries: list[str],
              engine: Engine | None = None) -> int:
    with _engine(engine).begin() as conn:
        return conn.execute(text("""
            INSERT INTO luma.sync_runs (city, window_start, window_end, queries)
            VALUES (:city, :window_start, :window_end, CAST(:queries AS text[]))
            RETURNING run_id
        """), {"city": city, "window_start": window_start, "window_end": window_end,
               "queries": queries}).scalar_one()


def save_events(run_id: int, query: str, found: list[tuple[LumaEvent, dict]],
                engine: Engine | None = None) -> set[str]:
    """Insert or update each (event, raw Luma entry) in one transaction; returns the ids that were new."""
    new: set[str] = set()
    with _engine(engine).begin() as conn:
        for event, raw in found:
            row = event.model_dump(include=set(COLUMNS))
            row.update(queries=[query], raw=json.dumps(raw, ensure_ascii=False), run_id=run_id)
            if conn.execute(UPSERT, row).scalar_one():
                new.add(event.event_id)
    return new


def finish_run(run_id: int, *, status: str, calls: int, failed_calls: int, events_seen: int,
               events_new: int, error: str | None = None, engine: Engine | None = None) -> None:
    with _engine(engine).begin() as conn:
        conn.execute(text("""
            UPDATE luma.sync_runs
               SET finished_at = now(), status = :status, calls = :calls, failed_calls = :failed_calls,
                   events_seen = :events_seen, events_new = :events_new, error = :error
             WHERE run_id = :run_id
        """), {"run_id": run_id, "status": status, "calls": calls, "failed_calls": failed_calls,
               "events_seen": events_seen, "events_new": events_new, "error": error})
