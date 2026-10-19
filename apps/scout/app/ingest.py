"""Fill the events table from one provider.   python -m app.ingest --source grok [--from 2026-11-01 --to 2026-11-30]

Guards for the paid provider: a daily spend cap and a cooldown between runs, both read from ingest_runs, so
they hold across restarts. Every run writes an ingest_runs row, success or not, and an error message never
contains a key.
"""

import argparse
import os
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Engine, text

from app import store
from app.adapters.base import Window
from app.db import get_engine


class GuardStop(Exception):
    """The run was refused before any paid call (spend cap or cooldown)."""


def check_guards(engine: Engine, source: str, now: datetime | None = None) -> None:
    if source != "grok":
        return
    cap = float(os.getenv("GROK_SPEND_CAP_USD", "2.00"))
    cooldown = int(os.getenv("GROK_COOLDOWN_SECONDS", "30"))
    now = now or datetime.now(timezone.utc)
    with engine.connect() as c:
        spent = c.execute(text("SELECT COALESCE(SUM(estimated_cost_usd), 0) FROM events.ingest_runs "
                               "WHERE source = :s AND started_at >= date_trunc('day', now())"), {"s": source}).scalar_one()
        last = c.execute(text("SELECT max(started_at) FROM events.ingest_runs WHERE source = :s"), {"s": source}).scalar_one()
    if float(spent) >= cap:
        raise GuardStop(f"daily spend cap reached (${float(spent):.2f} of ${cap:.2f})")
    if last is not None and (now - last).total_seconds() < cooldown:
        raise GuardStop(f"cooldown: wait {int(cooldown - (now - last).total_seconds())}s between runs")


def run(engine: Engine, adapter, window: Window, now: datetime | None = None) -> dict:
    check_guards(engine, adapter.name, now)
    run_id = store.start_run(engine, adapter.name, window.start, window.end)
    fetched, counts = 0, {}
    try:
        items = adapter.fetch(window)
        fetched = len(items)
        events = [e for e in (adapter.normalize(i, window) for i in items) if e is not None]
        counts = store.upsert_events(engine, events)
        counts["dropped"] = fetched - len(events)
        store.mark_past(engine)
    except Exception as exc:
        store.finish_run(engine, run_id, fetched, counts, adapter.last_cost_usd, error=f"{type(exc).__name__}: {exc}")
        raise
    store.finish_run(engine, run_id, fetched, counts, adapter.last_cost_usd)
    return {"fetched": fetched, **counts, "cost_usd": adapter.last_cost_usd}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, choices=["grok"])
    parser.add_argument("--from", dest="start", default=date.today().isoformat())
    parser.add_argument("--to", dest="end", default=(date.today() + timedelta(days=30)).isoformat())
    parser.add_argument("--handles", default="", help="comma separated X handles (max 20)")
    parser.add_argument("--limit", type=int, default=15)
    args = parser.parse_args()
    from app.adapters.grok import GrokAdapter
    adapter = GrokAdapter(handles=args.handles.split(",") if args.handles else None, limit=args.limit)
    window = Window(date.fromisoformat(args.start), date.fromisoformat(args.end))
    try:
        print(run(get_engine(), adapter, window))
    except GuardStop as stop:
        raise SystemExit(f"Not run: {stop}")


if __name__ == "__main__":
    main()
