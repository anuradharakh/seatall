"""Luma (Alberto's service, now a source of the events service): public events through Luma's MCP server, read-only.

`fetch` sweeps every query in every 7-day window with the saved SeatAll Luma sign-in (run `python -m scripts.luma_authorize`
once); each event is kept once with the queries that found it. `normalize` turns one raw Luma entry into our Event (so the
compile can redo it from the stored raw row); `landing_row` is the typed row for events.luma_events.
"""

import asyncio
from datetime import date, timedelta

from app.events import Event, map_category
from app.scope import is_work
from app.sources.base import Window
from app.sources.luma import settings
from app.sources.luma.client import connect, search_args, search_events
from app.sources.luma.errors import LumaToolError
from app.sources.luma.normalize import normalize_event, parse_result


def windows(start: date, days: int, size: int) -> list[tuple[date, date]]:
    """Whole-day windows covering [start, start + days): (first day, last day), both included."""
    end, out, day = start + timedelta(days=days), [], start
    while day < end:
        last = min(day + timedelta(days=size), end) - timedelta(days=1)
        out.append((day, last))
        day = last + timedelta(days=1)
    return out


def luma_category(title: str, hosts: list[str], calendar: str | None, queries: list[str]) -> str:
    """Our category for a Luma event, which has none of its own. `other` (dropped by the scope filter) for a work event:
    found by a work query, or work words in the title, hosts or the calendar it is listed on. Otherwise what the title
    says, else the most specific query that found it."""
    if settings.WORK_QUERIES & set(queries) or is_work(" | ".join(t for t in (title, *hosts, calendar) if t)):
        return "other"
    named = map_category(title)
    if named != "other":
        return named
    ordered = sorted((q for q in queries if q in settings.QUERY_CATEGORY), key=lambda q: settings.QUERY_ORDER.index(q)
                     if q in settings.QUERY_ORDER else len(settings.QUERY_ORDER))
    return settings.QUERY_CATEGORY[ordered[0]] if ordered else "other"


class LumaAdapter:
    name = "luma"
    table = "luma_events"

    def __init__(self, queries: list[str] | None = None, city: str = settings.DEFAULT_CITY, pause: float = 1.0,
                 window_days: int = settings.SYNC_WINDOW_DAYS, open_client=connect):
        self.queries = list(queries or settings.SYNC_QUERIES)
        self.city, self.pause, self.window_days, self._open = city, pause, window_days, open_client
        self.last_cost_usd: float | None = 0.0                        # free to call
        self.last_usage: dict | None = None

    def fetch(self, window: Window) -> list[dict]:
        return asyncio.run(self._fetch(window))

    async def _fetch(self, window: Window) -> list[dict]:
        spans = windows(window.start, (window.end - window.start).days + 1, self.window_days)
        found: dict[str, dict] = {}
        calls = failed = 0
        async with self._open() as (client, _):
            for query in self.queries:
                for first, last in spans:
                    if calls and self.pause:
                        await asyncio.sleep(self.pause)               # be gentle with Luma
                    calls += 1
                    try:
                        _, entries = parse_result(await search_events(client, search_args(query, self.city, first, last)))
                    except LumaToolError:
                        failed += 1
                        continue
                    for raw in entries:
                        event = normalize_event(raw)
                        if event is None or not window.contains(event.start_at.date()):
                            continue
                        kept = found.setdefault(event.event_id, {**raw, "_queries": []})
                        kept.update({k: v for k, v in raw.items()})   # the latest entry wins (guests, sold out, price change)
                        kept["_queries"] = sorted(set(kept["_queries"]) | {query})
        self.last_usage = {"calls": calls, "failed_calls": failed, "events": len(found), "queries": len(self.queries)}
        if calls and failed == calls:
            raise LumaToolError("Every Luma search failed.")
        return list(found.values())

    def normalize(self, item: dict, window: Window) -> Event | None:
        luma = normalize_event(item)
        if luma is None or luma.location_type == "online" or not window.contains(luma.start_at.date()):
            return None                                               # no id/title/time, an online event, or out of the window
        queries = list(item.get("_queries") or [])
        category = luma_category(luma.title, luma.hosts, (item.get("calendar") or {}).get("name"), queries)
        hosts = ", ".join(luma.hosts[:2])
        try:
            return Event(
                title=luma.title, category=category, start_at=luma.start_at, end_at=luma.end_at,
                timezone=luma.timezone or "America/Chicago", venue_name=luma.venue_name, address=luma.address,
                neighborhood=luma.neighborhood, lat=luma.lat, lng=luma.lng, price_text=luma.price_text,
                price_min_cents=luma.price_cents, is_free=luma.is_free, url=luma.url, image_url=luma.cover_url,
                summary=f"Hosted by {hosts}" if hosts else None, confidence="official", source="luma",
                source_id=luma.event_id, source_url=luma.url,
                raw={"queries": queries, "sold_out": luma.sold_out, "guest_count": luma.guest_count},
            )
        except ValueError:
            return None

    def landing_row(self, item: dict, event: Event) -> dict:
        """The typed row saved to events.luma_events (Alberto's columns, one for one, plus the raw Luma entry)."""
        luma = normalize_event(item)
        row = luma.model_dump(exclude={"source"})
        row.update(queries=sorted(item.get("_queries") or []), raw=item)
        return row
