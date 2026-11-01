"""Choose Chicago (the city's tourism body): festivals, museums, theatre, music, sports and free events.

Reads its public JSON events API (the standard WordPress "The Events Calendar" endpoint under /wp-json/, which its
robots.txt does not disallow; the iCal URLs ARE disallowed, so they are never used). Politeness: robots.txt asks every
visitor for a 20 second pause between requests, so there is one (DELAY_SECONDS) and few requests: the window is cut into
weeks and one page of up to 50 events is read per week. Our User-Agent says who we are.
Its terms forbid copying or publishing site content and name no feed or API, so until we have written permission this is
local development only; every event keeps a link back to Choose Chicago (`source_url`) for attribution.
Daily repeats of one exhibit or attraction (3 or more in the batch) collapse into a single running event.
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app.sources.base import Window
from app.events import Event, _norm, https_url, map_category

BASE = "https://www.choosechicago.com/wp-json/tribe/events/v1/events"
CATEGORIES = ("music-comedy", "theater-performing-arts", "festivals-fairs-special-events", "sports-recreation", "museums-galleries-exhibitions")
DELAY_SECONDS = 20
CHUNK_DAYS = 7
MAX_REQUESTS = 12
CHICAGO = ZoneInfo("America/Chicago")
USER_AGENT = "SeatAll-capstone/0.1 (UChicago capstone project; low volume; contact via the project repo)"
SERIES_MIN = 3
_VIRTUAL = re.compile(r"\b(digital|online|virtual)\b", re.I)
_COMEDY = re.compile(r"\b(comedy|comedian|stand-?up|improv|sketch)\b", re.I)
_PRICE = re.compile(r"\$\s*([\d,]+(?:\.\d+)?)")


class ChooseChicagoError(Exception):
    """The call failed; the message says what happened, nothing else."""


def _get(url: str, timeout: int = 40) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def weeks(window: Window, days: int = CHUNK_DAYS) -> list[Window]:
    out, start = [], window.start
    while start <= window.end:
        end = min(start + timedelta(days=days - 1), window.end)
        out.append(Window(start, end))
        start = end + timedelta(days=1)
    return out


class ChooseChicagoAdapter:
    name = "choose_chicago"
    table = "chicago_events"

    def __init__(self, per_page: int = 50, delay: float = DELAY_SECONDS, get=_get, sleep=time.sleep, max_requests: int = MAX_REQUESTS):
        self.per_page, self.delay, self._get, self._sleep, self.max_requests = min(max(per_page, 1), 50), delay, get, sleep, max_requests
        self.last_cost_usd: float | None = 0.0
        self.last_usage: dict | None = None

    def build_url(self, week: Window) -> str:
        return BASE + "?" + urlencode({"start_date": week.start.isoformat(), "end_date": week.end.isoformat(),
                                       "categories": ",".join(CATEGORIES), "per_page": self.per_page})

    def fetch(self, window: Window) -> list[dict]:
        events, seen, totals = [], set(), []
        chunks = weeks(window)[: self.max_requests]
        for i, week in enumerate(chunks):
            if i:
                self._sleep(self.delay)                              # robots.txt: a 20 second pause between requests
            data = self._call(self.build_url(week))
            totals.append(data.get("total"))
            for event in data.get("events") or []:
                key = (event.get("id"), event.get("start_date"))
                if key not in seen:
                    seen.add(key)
                    events.append(event)
        self.last_usage = {"requests": len(chunks), "total_matching_by_week": totals, "returned": len(events)}
        return events

    def _call(self, url: str) -> dict:
        for attempt in (1, 2):
            try:
                return self._get(url)
            except urllib.error.HTTPError as exc:
                if exc.code >= 500 and attempt == 1:
                    self._sleep(self.delay)
                    continue
                raise ChooseChicagoError(f"HTTP {exc.code} from choosechicago.com") from None
            except (urllib.error.URLError, TimeoutError, ValueError, ConnectionError) as exc:
                raise ChooseChicagoError(f"choosechicago.com request failed: {type(exc).__name__}") from None
        raise ChooseChicagoError("choosechicago.com request failed")

    def normalize(self, item: dict, window: Window) -> Event | None:
        venue = item.get("venue") if isinstance(item.get("venue"), dict) else {}
        venue_name = venue.get("venue") or ""
        if item.get("status") != "publish" or item.get("is_virtual") or _VIRTUAL.search(venue_name):
            return None                                              # unpublished, or not an in-person event
        tz = ZoneInfo(item.get("timezone") or "America/Chicago")
        try:
            start = datetime.fromisoformat(item["start_date"]).replace(tzinfo=tz)
            end = datetime.fromisoformat(item["end_date"]).replace(tzinfo=tz) if item.get("end_date") else None
        except (KeyError, ValueError, TypeError):
            return None
        if start.date() > window.end or (end or start).date() < window.start:
            return None
        all_day = bool(item.get("all_day"))
        cost = (item.get("cost") or "").strip()
        prices = [float(p.replace(",", "")) for p in _PRICE.findall(cost)]
        is_free = True if cost.lower().startswith("free") else (False if prices and min(prices) > 0 else None)
        slugs = [c.get("slug") for c in item.get("categories") or []]
        title = item.get("title")
        address = (venue.get("address") or "").strip()
        city = (venue.get("city") or "").strip()
        if address.upper() in ("", "NA", "N/A", "CHICAGO"):
            address = ""                                               # not a street address
        elif city and city.upper() not in ("NA", "N/A") and city.lower() not in address.lower():
            address = f"{address}, {city.title()}"
        address = address or None
        listing = https_url(item.get("url"))
        try:
            return Event(
                title=title, category=_category(slugs, title), start_at=start, end_at=end, all_day=all_day, timezone=str(tz),
                venue_name=venue_name or None, address=address,
                summary=item.get("excerpt") or item.get("description") or None,         # their own words about it (HTML is stripped, 280 chars kept)
                price_text=cost or None, price_min_cents=int(min(prices) * 100) if prices else None, is_free=is_free,
                url=https_url(item.get("website")) or listing or "", image_url=(item.get("image") or {}).get("url") if isinstance(item.get("image"), dict) else None,
                confidence="official", source="choose_chicago", source_id=hashlib.sha1((listing or str(item.get("id"))).encode()).hexdigest()[:16],
                source_url=listing, raw={"id": item.get("id"), "slug": item.get("slug"), "categories": slugs, "cost": cost, "website": item.get("website")},
            )
        except ValueError:
            return None

    def landing_row(self, item: dict, event: Event) -> dict:
        """The typed row saved to events.chicago_events (one row per day of a repeating event; the compile collapses them)."""
        venue = item.get("venue") if isinstance(item.get("venue"), dict) else {}
        return {
            "event_id": event.source_id, "site_id": item.get("id"), "slug": item.get("slug"), "title": event.title,
            "start_at": event.start_at, "end_at": event.end_at, "all_day": event.all_day, "timezone": event.timezone,
            "cost_text": (item.get("cost") or "").strip() or None, "is_free": event.is_free, "price_min_cents": event.price_min_cents,
            "categories": [c.get("slug") for c in item.get("categories") or [] if c.get("slug")],
            "venue_name": event.venue_name, "address": event.address, "city": venue.get("city"), "zip": venue.get("zip"),
            "website": item.get("website"), "listing_url": event.source_url or "", "image_url": event.image_url, "raw": item,
        }

    def finalize(self, events: list[Event]) -> list[Event]:
        """Collapse daily repeats (3 or more of the same title at the same venue) into one running event."""
        groups: dict[str, list[Event]] = {}
        for event in events:
            groups.setdefault(f"{_norm(event.title)}|{_norm(event.venue_name)}", []).append(event)
        out = []
        for key, group in groups.items():
            if len(group) < SERIES_MIN:
                out.extend(group)
                continue
            group.sort(key=lambda e: e.start_at)
            first = group[0]
            series = "cc-" + hashlib.sha1(key.encode()).hexdigest()[:12]
            last_end = max((e.end_at or e.start_at) for e in group)
            out.append(first.model_copy(update={"end_at": last_end, "series_key": series, "source_id": series,
                                                "all_day": any(e.all_day for e in group),
                                                "raw": {**first.raw, "_members": [e.source_id for e in group]}}))
        return out


def _category(slugs: list[str], title: str | None) -> str:
    if "music-comedy" in slugs:
        return "comedy_theatre" if _COMEDY.search(title or "") else "music"
    for slug, category in (("theater-performing-arts", "comedy_theatre"), ("sports-recreation", "sports"),
                           ("festivals-fairs-special-events", "festival_celebration"), ("museums-galleries-exhibitions", "arts_culture")):
        if slug in slugs:
            return category
    return map_category(title)
