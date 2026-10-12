"""Public traffic camera snapshots near a venue (IDOT Gateway / TravelMidwest, open data, no key).

Cameras show streets, never dining rooms: they are context (traffic, weather, foot traffic), not a
measure of how busy the restaurant is. Every failure returns an empty list so the booking screen
just hides the strip.
"""

import math
import os
import time
from urllib.parse import urlsplit

import requests

LAYER = os.getenv(
    "STREET_CAMS_LAYER_URL",
    "https://services2.arcgis.com/aIrBD8yn1TDTEXoz/arcgis/rest/services/TrafficCamerasTM_Public/FeatureServer/0",
)
IMAGE_HOST = "cctv.travelmidwest.com"
RADIUS_M = 3000
MAX_CAMERAS = 3
TIMEOUT = 3.0
CACHE_SECONDS = 300
MAX_IMAGE_BYTES = 1_000_000

_cache: dict[tuple[float, float], tuple[float, list[dict]]] = {}


def _meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(a))


def allowed_image(url: str) -> bool:
    """Only https snapshot JPEGs on the camera host may be fetched for the browser (no open proxy)."""
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc == IMAGE_HOST and parts.path.lower().endswith(".jpg")


def cameras_near(lat: float | None, lng: float | None) -> list[dict]:
    """Up to three fresh cameras within 3 km, nearest first: {label, distance_m, age_min, snapshot}."""
    if lat is None or lng is None:
        return []
    key = (round(lat, 3), round(lng, 3))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        resp = requests.get(f"{LAYER}/query", timeout=TIMEOUT, params={
            "geometry": f"{lng},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "outSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "distance": RADIUS_M, "units": "esriSRUnit_Meter",
            "outFields": "CameraLocation,x,y,SnapShot,AgeInMinutes,TooOld", "returnGeometry": "false",
            "resultRecordCount": 50, "f": "json",
        })
        resp.raise_for_status()
        features = resp.json().get("features") or []
    except (requests.RequestException, ValueError):
        return []
    found = []
    for f in features:
        a = f.get("attributes") or {}
        try:
            age = int(a.get("AgeInMinutes"))
            distance = _meters(lat, lng, float(a["y"]), float(a["x"]))
        except (TypeError, ValueError, KeyError):
            continue
        snap = a.get("SnapShot") or ""
        if str(a.get("TooOld")).lower() == "true" or not allowed_image(snap):
            continue
        found.append({"label": (a.get("CameraLocation") or "Traffic camera").strip()[:80],
                      "distance_m": int(distance), "age_min": age, "snapshot": snap})
    found.sort(key=lambda c: c["distance_m"])
    result = found[:MAX_CAMERAS]
    _cache[key] = (time.monotonic(), result)
    return result


def fetch_image(url: str) -> bytes | None:
    """The snapshot bytes, or None when it is not an allowed URL, is too big or cannot be fetched."""
    if not allowed_image(url):
        return None
    try:
        resp = requests.get(url, timeout=TIMEOUT)
        resp.raise_for_status()
    except requests.RequestException:
        return None
    return resp.content if len(resp.content) <= MAX_IMAGE_BYTES else None


def tag_venues(venues: list[dict]) -> list[dict]:
    """The venues with `live_cams` (how many fresh cameras are within 3 km, 0 to 3), looked up in parallel."""
    from concurrent.futures import ThreadPoolExecutor
    if not venues:
        return venues
    with ThreadPoolExecutor(max_workers=min(8, len(venues))) as pool:
        counts = list(pool.map(lambda v: len(cameras_near(v.get("lat"), v.get("lng"))), venues))
    return [{**v, "live_cams": n} for v, n in zip(venues, counts)]
