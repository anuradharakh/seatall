"""Venue photos (UX refresh B3, decision Q4): a place's first Google photo, found by its place id.

The app shows `/api/places/photo?place_id=…`; the server asks Places (New) for that place's photos, then for a
short-lived image link (`skipHttpRedirect`), and sends the browser there. The API key never leaves the server, and
nothing new is stored: the place id is the only Places data we keep (it is exempt from Google's caching limits), and
photo names, which expire, are looked up fresh. Two billed calls per photo the first time a browser shows it; the
redirect tells the browser to keep it for a day (decided 2026-10-29).
"""

import logging
import os
import re

import requests

log = logging.getLogger(__name__)

BASE = "https://places.googleapis.com/v1"
PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{20,300}$")      # a Google place id (27+ characters); demo ids never reach Google
MIN_WIDTH, MAX_WIDTH = 100, 1600
TIMEOUT = 10


def photo_url(place_id: str, width: int = 600) -> str | None:
    """A link to the place's first photo at about `width` pixels, or None (no key, not a place id, no photo, an error)."""
    key = os.getenv("GOOGLE_PLACES_API_KEY")
    if not key or not PLACE_ID.match(place_id or ""):
        return None
    width = max(MIN_WIDTH, min(MAX_WIDTH, int(width)))
    try:
        r = requests.get(f"{BASE}/places/{place_id}", timeout=TIMEOUT,
                         headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "photos"})
        if r.status_code != 200:
            return None
        photos = r.json().get("photos") or []
        if not photos or not photos[0].get("name"):
            return None
        m = requests.get(f"{BASE}/{photos[0]['name']}/media", timeout=TIMEOUT, headers={"X-Goog-Api-Key": key},
                         params={"maxWidthPx": width, "skipHttpRedirect": "true"})
        return m.json().get("photoUri") if m.status_code == 200 else None
    except (requests.RequestException, ValueError):
        log.warning("place photo lookup failed for %s", place_id, exc_info=True)
        return None
