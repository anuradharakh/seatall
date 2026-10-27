"""Muse (Meta's AI agent), as a source: events a user's Muse sends to our webhook (it pushes, we never fetch).

The webhook (`webhook/main.py`) extracts events from whatever Muse posts, lands them in events.muse_events and compiles.
`normalize` maps one stored event (the extractor's JSON) to our Event. These are a person's social posts, not a verified
listing, so they are `unconfirmed` (hidden by retrieval until another source agrees), and an event without an https link
cannot be shown, so it stays landed but is not compiled.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.events import Event, https_url, map_category
from app.sources.base import Window
from app.sources.muse.store import landing_row as _landing_row

CHICAGO = ZoneInfo("America/Chicago")
# Alberto's extractor labels tech, ai, music or other; only music is a clear friends' outing, the rest are re-guessed from the title.
CATEGORY = {"music": "music"}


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
        try:
            return Event(
                title=item["title"], category=CATEGORY.get(item.get("category")) or map_category(item["title"]), start_at=start,
                all_day=all_day, venue_name=item.get("venue"), url=url, confidence="unconfirmed", source="muse",
                summary=f"Shared from {platform}" if platform and platform != "other" else None,
                source_id=item["_event_id"], source_url=url, raw={"platform": platform},
            )
        except ValueError:
            return None

    def landing_row(self, item: dict, event: Event, user_ref: str = "", delivery_id: str | None = None) -> dict:
        return _landing_row(user_ref, delivery_id or "", item)
