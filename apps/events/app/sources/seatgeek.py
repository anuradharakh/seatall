"""SeatGeek: ticketed concerts, sports, theatre and shows with exact times, venues and coordinates.

One call per kind of event (concerts, festivals, comedy, theatre, sports) per window: Chicago and 30 miles around it (SeatGeek's
own geo filter), the most popular of each first.
The client id comes from app.secrets and goes only in the request; errors never contain the URL, so never the key.
Everything here is `official`: SeatGeek is a ticket seller, the link goes to its page.
Whether we may store SeatGeek data beyond local development depends on its API terms (not yet read: see
docs/events/DESIGN.md), so treat the table as local until that is settled.
"""

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app.sources.base import Window
from app.events import Event, https_url, map_category
from app.secrets import SecretUnavailable, get_secret

BASE = "https://api.seatgeek.com/2/events"
LOOP = (41.8781, -87.6298)
RANGE_MILES = 30
CHICAGO = ZoneInfo("America/Chicago")
USER_AGENT = "SeatAll-capstone/0.1"

# Taxonomy names (SeatGeek's own) to our categories; the first taxonomy that matches wins.
TAXONOMY = {
    "concert": "music", "music_festival": "music", "band": "music", "classical": "music", "opera": "music", "dance_performance_tour": "music",
    "comedy": "comedy_theatre", "theater": "comedy_theatre", "broadway": "comedy_theatre", "musical": "comedy_theatre", "theatre": "comedy_theatre",
    "sports": "sports", "family": "family", "literary": "arts_culture", "film": "arts_culture", "entertainment": "arts_culture",
}
_CITY_SUFFIX = re.compile(r"\s+-\s+Chicago(?:,?\s*IL)?\s*$", re.I)


# One call per kind, so the most popular games cannot crowd out concerts and shows (SeatGeek is free to call).
KINDS = ("concert", "music_festival", "comedy", "theater", "sports")


class SeatGeekError(Exception):
    """The call failed; the message never contains the key or the URL."""


def _get(url: str, timeout: int = 30) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


class SeatGeekAdapter:
    name = "seatgeek"
    table = "seatgeek_events"

    def __init__(self, client_id: str | None = None, limit: int = 15, get=_get, sleep=time.sleep):
        self._client_id, self.limit, self._get, self._sleep = client_id, min(max(limit, 1), 100), get, sleep
        self.last_cost_usd: float | None = 0.0                       # free to call
        self.last_usage: dict | None = None

    def build_url(self, window: Window, client_id: str, kind: str) -> str:
        return BASE + "?" + urlencode({
            "client_id": client_id, "taxonomies.name": kind, "lat": LOOP[0], "lon": LOOP[1], "range": f"{RANGE_MILES}mi",
            "datetime_local.gte": window.start.isoformat(), "datetime_local.lte": f"{window.end.isoformat()}T23:59:59",
            "sort": "score.desc", "per_page": self.limit,
        })

    def fetch(self, window: Window) -> list[dict]:
        client_id = self._client_id
        if client_id is None:
            try:
                client_id = get_secret("SEATGEEK_CLIENT_ID")
            except SecretUnavailable as exc:
                raise SeatGeekError(str(exc)) from None
        events, seen, totals = [], set(), {}
        for kind in KINDS:                                           # `limit` events of each kind
            data = self._call(self.build_url(window, client_id, kind))
            totals[kind] = (data.get("meta") or {}).get("total")
            for event in data.get("events") or []:
                if event.get("id") not in seen:
                    seen.add(event.get("id"))
                    events.append(event)
        self.last_usage = {"total_matching_by_kind": totals, "returned": len(events), "per_kind": self.limit}
        return events

    def _call(self, url: str) -> dict:
        for attempt in (1, 2):
            try:
                return self._get(url)
            except urllib.error.HTTPError as exc:
                if exc.code >= 500 and attempt == 1:
                    self._sleep(2)                                   # one retry on a server error; a 429 or 403 stops the run
                    continue
                raise SeatGeekError(f"HTTP {exc.code} from SeatGeek" + (" (check the client id)" if exc.code == 403 else "")) from None
            except (urllib.error.URLError, TimeoutError, ValueError, ConnectionError) as exc:
                raise SeatGeekError(f"SeatGeek request failed: {type(exc).__name__}") from None
        raise SeatGeekError("SeatGeek request failed")

    def normalize(self, item: dict, window: Window) -> Event | None:
        if (item.get("status") or "normal") != "normal" or item.get("conditional") or item.get("date_tbd"):
            return None                                              # postponed, cancelled, tentative or undated
        venue = item.get("venue") or {}
        tz = ZoneInfo(venue["timezone"]) if venue.get("timezone") else CHICAGO
        try:
            local = datetime.fromisoformat(item["datetime_local"])
        except (KeyError, ValueError, TypeError):
            return None
        all_day = bool(item.get("time_tbd") or item.get("datetime_tbd"))
        if all_day:
            local = local.replace(hour=0, minute=0, second=0)          # SeatGeek sends a placeholder time when the time is not announced
        start = local.replace(tzinfo=tz)
        if not window.contains(start.date()):
            return None
        location = venue.get("location") or {}
        stats = item.get("stats") or {}
        lowest = stats.get("lowest_price")
        names = [t.get("name") for t in item.get("taxonomies") or []]
        title = _CITY_SUFFIX.sub("", item.get("short_title") or item.get("title") or "")
        address = ", ".join(x for x in (venue.get("address"), venue.get("extended_address")) if x)
        image = next((p.get("image") for p in item.get("performers") or [] if p.get("image")), None)
        try:
            return Event(
                title=title, category=self._category(names, item.get("type"), title), start_at=start, all_day=all_day,
                timezone=str(tz), venue_name=venue.get("name"), address=address or None,
                lat=location.get("lat"), lng=location.get("lon"),
                price_text=f"from ${lowest:g}" if isinstance(lowest, (int, float)) and lowest > 0 else None,
                price_min_cents=int(lowest * 100) if isinstance(lowest, (int, float)) and lowest > 0 else None,
                url=https_url(item.get("url")) or "", image_url=image, confidence="official", source="seatgeek",
                source_id=str(item["id"]), source_url=https_url(item.get("url")),
                raw={k: item.get(k) for k in ("id", "type", "popularity", "score", "announce_date", "short_title")} | {"taxonomies": names},
            )
        except (ValueError, KeyError):
            return None

    def landing_row(self, item: dict, event: Event) -> dict:
        """The typed row saved to events.seatgeek_events (the raw item goes with it, so the compile can be redone)."""
        venue, stats = item.get("venue") or {}, item.get("stats") or {}
        return {
            "event_id": str(item["id"]), "title": event.title, "short_title": item.get("short_title"), "type": item.get("type"),
            "taxonomies": [t["name"] for t in item.get("taxonomies") or [] if t.get("name")], "status": item.get("status"),
            "start_at": event.start_at, "time_tbd": bool(item.get("time_tbd") or item.get("datetime_tbd")), "timezone": event.timezone,
            "url": event.url, "image_url": event.image_url, "venue_name": event.venue_name, "address": event.address,
            "city": venue.get("city"), "state": venue.get("state"), "lat": event.lat, "lng": event.lng,
            "performers": [p["name"] for p in item.get("performers") or [] if p.get("name")],
            "popularity": item.get("popularity"), "score": item.get("score"), "lowest_price": stats.get("lowest_price"),
            "average_price": stats.get("average_price"), "highest_price": stats.get("highest_price"), "raw": item,
        }

    @staticmethod
    def _category(names: list[str], event_type: str | None, title: str) -> str:
        for name in names:
            if name in TAXONOMY:
                return TAXONOMY[name]
        if event_type in TAXONOMY:
            return TAXONOMY[event_type]
        return map_category(event_type, title)
