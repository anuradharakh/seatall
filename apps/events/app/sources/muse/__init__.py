"""Muse (Meta's AI agent), as a source: events a user's Muse sends to our webhook (it pushes, we never fetch).

The webhook (`webhook/main.py`) extracts events from whatever Muse posts, lands them in events.muse_events and compiles.
`normalize` maps one stored event (format v1, docs/events/MUSE_V2_PLAN.md; older rows simply lack the new fields) to our
Event. Muse events are `corroborated` (decided 2026-11-03): shown on their own, without the "unconfirmed" caution, one notch
below an official listing; confidence only goes up, so the same event on SeatGeek or Choose Chicago makes it `official`.
An event without an https link cannot be shown, so it stays landed but is not compiled.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.events import Category, Event, https_url, map_category
from app.sources.base import Window
from app.sources.muse.store import landing_row as _landing_row

CHICAGO = ZoneInfo("America/Chicago")
# A category of ours is kept as sent; "other" and the text extractor's old "tech" / "ai" are re-guessed from the title.
KEPT_CATEGORIES = set(Category.__args__) - {"other"}


class MuseAdapter:
    name = "muse"
    table = "muse_events"
    last_cost_usd: float | None = 0.0
    last_usage: dict | None = None

    def fetch(self, window: Window) -> list[dict]:
        return []                                                     # push only: nothing to pull

    def normalize(self, item: dict, window: Window) -> Event | None:
        url = https_url(item.get("source_url"))
        if url is None or not item.get("title") or not item.get("_event_id"):
            return None
        if item.get("starts_at"):
            start, all_day = datetime.fromisoformat(item["starts_at"]), False
        elif item.get("start_date"):
            start, all_day = datetime.fromisoformat(item["start_date"]).replace(tzinfo=CHICAGO), True
        else:
            return None
        if not window.contains(start.astimezone(CHICAGO).date()):
            return None
        platform = item.get("source_platform")
        category = item.get("category")
        try:
            return Event(
                title=item["title"], category=category if category in KEPT_CATEGORIES else map_category(item["title"]),
                start_at=start, end_at=datetime.fromisoformat(item["ends_at"]) if item.get("ends_at") else None, all_day=all_day,
                venue_name=item.get("venue"), address=item.get("address"), neighborhood=item.get("neighborhood"),
                lat=item.get("lat"), lng=item.get("lng"), price_text=item.get("price_text"), is_free=item.get("is_free"),
                url=url, image_url=item.get("image_url"), confidence="corroborated", source="muse",
                summary=item.get("summary") or (f"Shared from {platform}" if platform and platform != "other" else None),
                source_id=item["_event_id"], source_url=url, raw={"platform": platform},
            )
        except ValueError:
            return None

    def landing_row(self, item: dict, event: Event, user_ref: str = "", delivery_id: str | None = None) -> dict:
        return _landing_row(user_ref, delivery_id or "", item)
