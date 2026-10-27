"""Find events: hard filters in SQL, a transparent score, then a diversity pick. No LLM, no network.

Filters (all exact): active status, overlap with the date window, category, free, minimum confidence and, when a
place is given, a bounding box then the true distance. Keywords never exclude: they only raise the rank of events
whose title, venue or summary match (full-text). The score blends relevance, how soon, distance, confidence and
free; semantic similarity (embeddings) plugs into `relevance` later without touching the filters.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

CONFIDENCE_RANK = {"unconfirmed": 0, "corroborated": 1, "official": 2}
CONFIDENCE_SCORE = {"official": 1.0, "corroborated": 0.7, "unconfirmed": 0.3}
WEIGHTS = {"relevance": 0.35, "soon": 0.20, "distance": 0.20, "confidence": 0.15, "free": 0.10}
MAX_PER_VENUE = 2
CANDIDATES = 200


@dataclass
class Query:
    start: date
    end: date                                 # inclusive
    lat: float | None = None
    lng: float | None = None
    radius_km: float | None = None
    categories: list[str] = field(default_factory=list)
    free_only: bool = False
    keywords: list[str] = field(default_factory=list)
    min_confidence: str = "corroborated"      # official and corroborated by default; "unconfirmed" shows everything
    limit: int = 6
    timezone: str = "America/Chicago"
    not_before: date | None = None            # the caller's earliest day (tomorrow): the window never starts before it


def _km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _bounds(q: Query) -> tuple[datetime, datetime]:
    tz = ZoneInfo(q.timezone)
    start = max(q.start, q.not_before) if q.not_before else q.start
    return (datetime.combine(start, time.min, tzinfo=tz), datetime.combine(max(q.end, start) + timedelta(days=1), time.min, tzinfo=tz))


def candidates(engine: Engine, q: Query) -> list[dict]:
    lo, hi = _bounds(q)
    where = ["e.status = 'active'", "COALESCE(e.end_at, e.start_at) >= :lo", "e.start_at < :hi",
             "CASE e.confidence WHEN 'official' THEN 2 WHEN 'corroborated' THEN 1 ELSE 0 END >= :minconf"]
    params = {"lo": lo, "hi": hi, "minconf": CONFIDENCE_RANK[q.min_confidence], "n": CANDIDATES,
              "kw": " ".join(q.keywords).strip()}
    if q.categories:
        where.append("e.category = ANY(:cats)")
        params["cats"] = list(q.categories)
    if q.free_only:
        where.append("e.is_free IS TRUE")
    if q.lat is not None and q.lng is not None and q.radius_km:
        dlat = q.radius_km / 111.0
        dlng = q.radius_km / (111.0 * max(math.cos(math.radians(q.lat)), 0.01))
        where.append("(e.lat IS NULL OR (e.lat BETWEEN :la AND :lb AND e.lng BETWEEN :ma AND :mb))")
        params.update(la=q.lat - dlat, lb=q.lat + dlat, ma=q.lng - dlng, mb=q.lng + dlng)
    rank = "ts_rank_cd(e.search_text, websearch_to_tsquery('english', :kw), 32)" if params["kw"] else "0"
    sql = (f"SELECT e.*, {rank} AS text_rank, "
           "(SELECT array_agg(s.source ORDER BY s.source) FROM events.event_sources s WHERE s.event_id = e.id) AS sources "
           f"FROM events.seatall_events e WHERE {' AND '.join(where)} ORDER BY e.start_at LIMIT :n")
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings()]


def score(row: dict, q: Query, lo: datetime) -> tuple[float, float | None]:
    """(score 0..1, distance in km or None)."""
    km = None
    if q.lat is not None and q.lng is not None and row["lat"] is not None:
        km = _km(q.lat, q.lng, row["lat"], row["lng"])
    relevance = min(1.0, float(row["text_rank"] or 0) * 4) if q.keywords else 0.5
    days = max(0.0, (max(row["start_at"], lo) - lo).total_seconds() / 86400)
    soon = 1.0 / (1.0 + days / 7.0)
    if q.lat is None:
        distance = 0.5
    elif km is None:
        distance = 0.4                                        # unknown place: neither rewarded nor shut out
    else:
        distance = 1.0 - min(km / (q.radius_km or 5.0), 1.0)
    free = 1.0 if row["is_free"] else 0.0
    total = (WEIGHTS["relevance"] * relevance + WEIGHTS["soon"] * soon + WEIGHTS["distance"] * distance
             + WEIGHTS["confidence"] * CONFIDENCE_SCORE[row["confidence"]] + WEIGHTS["free"] * free)
    return total, km


def search(engine: Engine, q: Query) -> list[dict]:
    lo, _ = _bounds(q)
    scored = []
    for row in candidates(engine, q):
        total, km = score(row, q, lo)
        if q.radius_km and km is not None and km > q.radius_km:
            continue                                          # inside the bounding box but outside the circle
        scored.append((total, row["start_at"], row, km))
    scored.sort(key=lambda t: (-t[0], t[1]))
    picked, series, venues = [], set(), {}
    for total, _, row, km in scored:
        if row["series_key"] and row["series_key"] in series:
            continue                                          # one entry per recurring series
        venue = (row["venue_name"] or "").lower()
        if venue and venues.get(venue, 0) >= MAX_PER_VENUE:
            continue                                          # not six shows from one room
        if row["series_key"]:
            series.add(row["series_key"])
        venues[venue] = venues.get(venue, 0) + 1
        picked.append({
            "id": str(row["id"]), "title": row["title"], "category": row["category"], "start_at": row["start_at"],
            "end_at": row["end_at"], "all_day": row["all_day"], "venue_name": row["venue_name"],
            "neighborhood": row["neighborhood"], "address": row["address"], "lat": row["lat"], "lng": row["lng"],
            "price_text": row["price_text"], "is_free": row["is_free"], "url": row["url"], "image_url": row["image_url"],
            "summary": row["summary"], "confidence": row["confidence"], "sources": list(row["sources"] or []),
            "distance_km": None if km is None else round(km, 1), "score": round(total, 3),
        })
        if len(picked) == q.limit:
            break
    return picked
