"""Fetch one source into its landing table, then compile it into seatall_events.
    python -m app.ingest --source grok   (this month and next: two calls)

fetch -> save each event in the source's own table (typed fields + raw JSON) -> compile (app/compile.py).

Guards for the paid provider: a daily spend cap and a cooldown between runs, both read from ingest_runs, so
they hold across restarts. Every run writes an ingest_runs row, success or not, and an error message never
contains a key.
"""

import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import Engine, text

from app import compile as compile_events
from app import store
from app.sources.base import Window
from app.db import get_engine
from app.scope import earliest_day


class GuardStop(Exception):
    """The run was refused before any paid call (spend cap or cooldown)."""


def check_guards(engine: Engine, source: str, now: datetime | None = None, cooldown_applies: bool = True) -> None:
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
    if cooldown_applies and last is not None and (now - last).total_seconds() < cooldown:
        raise GuardStop(f"cooldown: wait {int(cooldown - (now - last).total_seconds())}s between runs")


def month_windows(today: date, months: int = 2) -> list[Window]:
    """This month (from `today`) and the following ones: one provider call each, so two calls cover two months."""
    windows, first = [], today
    for _ in range(months):
        next_first = (first.replace(day=1) + timedelta(days=32)).replace(day=1)
        windows.append(Window(first, next_first - timedelta(days=1)))
        first = next_first
    return windows


def run(engine: Engine, adapter, window: Window, now: datetime | None = None, cooldown_applies: bool = True, today: date | None = None) -> dict:
    check_guards(engine, adapter.name, now, cooldown_applies)
    run_id = store.start_run(engine, adapter.name, window.start, window.end)
    fetched, counts = 0, {}
    try:
        items = adapter.fetch(window)
        fetched = len(items)
        events = [(item, adapter.normalize(item, window)) for item in items]
        rows = [adapter.landing_row(item, event) for item, event in events if event is not None]
        saved = store.save_source_rows(engine, adapter.table, rows, run_id)                  # what the source said, kept as it came
        counts = compile_events.compile_source(engine, adapter, now=now, today=today)         # then the app's table
        counts.update(dropped=fetched - len(rows), landed_new=saved["new"], landed_updated=saved["updated"])
    except Exception as exc:
        usage = getattr(adapter, "last_usage", None) or {}
        store.finish_run(engine, run_id, fetched, counts, adapter.last_cost_usd, error=f"{type(exc).__name__}: {exc}",
                         calls=usage.get("calls", 0), failed_calls=usage.get("failed_calls", 0), details=usage)
        raise
    usage = getattr(adapter, "last_usage", None) or {}
    store.finish_run(engine, run_id, fetched, counts, adapter.last_cost_usd,
                     calls=usage.get("calls", 0), failed_calls=usage.get("failed_calls", 0), details=usage)
    result = {"fetched": fetched, **counts, "cost_usd": adapter.last_cost_usd, "usage": getattr(adapter, "last_usage", None)}
    if fetched == 0:
        result["answer_head"] = (getattr(adapter, "last_text", "") or "")[:600]     # why nothing came back (model text only, no secrets)
    return result


def run_all(engine: Engine, adapter, windows: list[Window], now: datetime | None = None, today: date | None = None) -> list[dict]:
    """One run per window. The cooldown guards the start of the batch, not the calls inside it; the spend cap
    is checked before every call."""
    return [run(engine, adapter, w, now, cooldown_applies=(i == 0), today=today) for i, w in enumerate(windows)]


def save_raw(adapter) -> None:
    """Keep the last provider response in apps/events/.tmp (git-ignored) so a surprising result can be inspected
    without paying for another call. It holds public post text and no keys."""
    response = getattr(adapter, "last_response", None)
    if response:
        folder = Path(__file__).resolve().parent.parent / ".tmp"
        folder.mkdir(exist_ok=True)
        (folder / f"{adapter.name}_last_response.json").write_text(json.dumps(response, indent=1))
        print("raw response saved to", folder / f"{adapter.name}_last_response.json")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, choices=["grok", "seatgeek", "choose_chicago", "luma"])
    parser.add_argument("--months", type=int, default=2, help="this month and the next (one call each); ignored with --from/--to")
    parser.add_argument("--from", dest="start", default=None)
    parser.add_argument("--to", dest="end", default=None)
    parser.add_argument("--handles", default="", help="comma separated X handles (max 20)")
    parser.add_argument("--limit", type=int, default=None, help="events asked for per call (default: 25 for SeatGeek and Choose Chicago, 40 for Grok)")
    parser.add_argument("--replay", default="", help="re-ingest a saved response file instead of calling xAI (no cost)")
    args = parser.parse_args()
    handles = args.handles.split(",") if args.handles else None
    if args.source == "seatgeek":
        from app.sources.seatgeek import SeatGeekAdapter
        adapter = SeatGeekAdapter(limit=args.limit or 25)
    elif args.source == "luma":
        from app.sources.luma import LumaAdapter
        adapter = LumaAdapter()
    elif args.source == "choose_chicago":
        from app.sources.choose_chicago import ChooseChicagoAdapter
        adapter = ChooseChicagoAdapter(per_page=args.limit or 25)
    else:
        from app.sources import grok
        adapter = grok.replay(args.replay, handles=handles, limit=args.limit or 40) if args.replay else grok.GrokAdapter(handles=handles, limit=args.limit or 40)
    if args.start and args.end:
        windows = [Window(date.fromisoformat(args.start), date.fromisoformat(args.end))]
    else:
        windows = month_windows(earliest_day(), args.months)       # from tomorrow
    try:
        for window, result in zip(windows, run_all(get_engine(), adapter, windows)):
            print(window.start, "to", window.end, result)
            save_raw(adapter)
    except GuardStop as stop:
        raise SystemExit(f"Not run: {stop}")


if __name__ == "__main__":
    main()
