"""Fetch venue photos live from Google Places. Photos stay in memory; nothing is saved.

Places rule (see README): only Place IDs may be stored. Photo names expire, so they are
fetched fresh on every run and never written down."""
from dataclasses import dataclass

import requests

from . import config

BASE = "https://places.googleapis.com/v1"


@dataclass
class VenuePhoto:
    data: bytes
    mime_type: str
    attributions: list[str]    # author names, to show if a photo is ever displayed


def fetch_photos(place_id: str, n: int = config.PHOTOS_PER_VENUE, max_width_px: int = 1024) -> list[VenuePhoto]:
    key = config.GOOGLE_PLACES_API_KEY
    r = requests.get(f"{BASE}/places/{place_id}",
                     headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "photos"}, timeout=30)
    r.raise_for_status()
    photos = []
    for p in r.json().get("photos", [])[:n]:
        m = requests.get(f"{BASE}/{p['name']}/media", params={"maxWidthPx": max_width_px, "key": key}, timeout=60)
        m.raise_for_status()
        authors = [a.get("displayName", "") for a in p.get("authorAttributions", [])]
        photos.append(VenuePhoto(m.content, m.headers.get("content-type", "image/jpeg").split(";")[0], authors))
    return photos
