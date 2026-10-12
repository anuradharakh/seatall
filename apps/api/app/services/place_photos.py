"""Google Places photos for a venue, fetched through the API so the key never reaches the browser.

Photo references are cached for a day and the images for an hour. Every failure (no key, a demo
venue that is not a real Google place, quota) returns no photos and the gallery shows only what it has.
"""

import os
import re
import time

import requests

MAX_PHOTOS = 4
WIDTH_PX = 800
TIMEOUT = 8.0
REFS_SECONDS = 24 * 3600
IMAGE_SECONDS = 3600
MAX_CACHED_IMAGES = 40
_NAME = re.compile(r"^places/[\w-]+/photos/[\w-]+$")
_PLACE = re.compile(r"^[\w-]{5,200}$")

_refs: dict[str, tuple[float, list[dict]]] = {}
_images: dict[str, tuple[float, bytes]] = {}


def _key() -> str:
    return os.getenv("GOOGLE_PLACES_API_KEY", "")


def photo_refs(place_id: str | None) -> list[dict]:
    """Up to four {name, credit} for the place (credit is the photographer Google requires us to show)."""
    if not place_id or not _key() or not _PLACE.match(place_id):
        return []
    hit = _refs.get(place_id)
    if hit and time.monotonic() - hit[0] < REFS_SECONDS:
        return hit[1]
    try:
        resp = requests.get(f"https://places.googleapis.com/v1/places/{place_id}", timeout=TIMEOUT,
                            headers={"X-Goog-Api-Key": _key(), "X-Goog-FieldMask": "photos"})
        resp.raise_for_status()
        photos = resp.json().get("photos") or []
    except (requests.RequestException, ValueError):
        return []
    refs = []
    for p in photos:
        name = p.get("name") or ""
        if not _NAME.match(name):
            continue
        authors = p.get("authorAttributions") or [{}]
        refs.append({"name": name, "credit": str(authors[0].get("displayName") or "")[:80]})
        if len(refs) == MAX_PHOTOS:
            break
    _refs[place_id] = (time.monotonic(), refs)
    return refs


def photo_bytes(name: str) -> bytes | None:
    """The image for one photo reference, or None."""
    if not _key() or not _NAME.match(name or ""):
        return None
    hit = _images.get(name)
    if hit and time.monotonic() - hit[0] < IMAGE_SECONDS:
        return hit[1]
    try:
        resp = requests.get(f"https://places.googleapis.com/v1/{name}/media", timeout=TIMEOUT,
                            params={"maxWidthPx": WIDTH_PX}, headers={"X-Goog-Api-Key": _key()})
        resp.raise_for_status()
    except requests.RequestException:
        return None
    if not resp.headers.get("content-type", "").startswith("image/"):
        return None
    if len(_images) >= MAX_CACHED_IMAGES:
        _images.pop(next(iter(_images)))
    _images[name] = (time.monotonic(), resp.content)
    return resp.content
