"""Save the upcoming Luma events in Chicago to Postgres (schema `luma`).

    python -m scripts.sync                                  # the 10 default queries, next 30 days
    python -m scripts.sync --query jazz --query trivia --days 14

Luma returns at most 10 events per search, ranked by relevance, with no pagination. So the
sync searches every query in every 7-day window (10 queries x 5 windows = 50 searches) and
saves each event once. Uses the saved sign-in (run `python -m scripts.authorize` first).
Each run is a row in luma.sync_runs: ok, partial (some searches failed) or failed.
"""

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from app import config, store
from app.errors import LumaNotAuthorized, LumaToolError, LumaUnavailable
from app.luma_client import connect, search_args, search_events
from app.normalize import normalize_event, parse_result


def windows(start: date, days: int, size: int) -> list[tuple[date, date]]:
    """Whole-day windows covering [start, start + days): (first day, last day), both included."""
    end, out, day = start + timedelta(days=days), [], start
    while day < end:
        last = min(day + timedelta(days=size), end) - timedelta(days=1)
        out.append((day, last))
        day = last + timedelta(days=1)
    return out


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=timezone.utc)


@dataclass
class Totals:
    calls: int = 0
    failed_calls: int = 0
    seen: set[str] = field(default_factory=set)
    new: set[str] = field(default_factory=set)

    def counts(self) -> dict:
        return {"calls": self.calls, "failed_calls": self.failed_calls,
                "events_seen": len(self.seen), "events_new": len(self.new)}


async def sync(queries: list[str], *, city: str = config.DEFAULT_CITY, days: int = config.SYNC_DAYS,
               window_days: int = config.SYNC_WINDOW_DAYS, today: date | None = None,
               pause: float = 1.0, open_client=connect, engine=None) -> dict:
    """One sync run; returns its counts and status. `open_client` is swapped out in tests."""
    today = today or datetime.now(timezone.utc).date()
    spans = windows(today, days, window_days)
    window_start, window_end = _midnight(spans[0][0]), _midnight(spans[-1][1] + timedelta(days=1))
    run_id = store.start_run(city=city, window_start=window_start, window_end=window_end,
                             queries=queries, engine=engine)
    totals = Totals()
    try:
        async with open_client() as (client, _):
            for query in queries:
                for first, last in spans:
                    if totals.calls and pause:
                        await asyncio.sleep(pause)    # be gentle with Luma
                    totals.calls += 1
                    label = f"{query!r} {first}..{last}"
                    try:
                        _, entries = parse_result(await search_events(client, search_args(query, city, first, last)))
                    except LumaToolError as exc:
                        totals.failed_calls += 1
                        print(f"{label}: failed ({exc})")
                        continue
                    found = [(event, raw) for raw in entries
                             if (event := normalize_event(raw)) and window_start <= event.start_at < window_end]
                    new = store.save_events(run_id, query, found, engine=engine)
                    totals.seen.update(e.event_id for e, _ in found)
                    totals.new.update(new)
                    print(f"{label}: {len(found)} events ({len(new)} new)")
    except Exception as exc:
        store.finish_run(run_id, status="failed", error=f"{type(exc).__name__}: {exc}", engine=engine,
                         **totals.counts())
        raise
    status = "ok" if not totals.failed_calls else ("failed" if totals.failed_calls == totals.calls else "partial")
    store.finish_run(run_id, status=status, engine=engine, **totals.counts())
    return {"run_id": run_id, "status": status, **totals.counts()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--query", action="append", help="Search text (repeatable; default: the 10 in app/config.py)")
    parser.add_argument("--days", type=int, default=config.SYNC_DAYS)
    parser.add_argument("--pause", type=float, default=1.0, help="Seconds between searches (default 1)")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    queries = [q.strip() for q in (args.query or config.SYNC_QUERIES) if q.strip()]
    try:
        summary = asyncio.run(sync(queries, days=args.days, pause=args.pause))
    except (LumaNotAuthorized, LumaUnavailable) as exc:
        raise SystemExit(str(exc)) from None
    print(f"Run {summary['run_id']}: {summary['status']}, {summary['calls']} searches "
          f"({summary['failed_calls']} failed), {summary['events_seen']} events, {summary['events_new']} new")


if __name__ == "__main__":
    main()
