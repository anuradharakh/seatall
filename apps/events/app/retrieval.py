"""Find events: hard filters in SQL, a transparent score, then a diversity pick. No LLM, no network.

Filters (all exact): active status, overlap with the date window, category, free, minimum confidence and, when a
place is given, a bounding box then the true distance. Keywords never exclude: they only raise the rank of events
whose title, venue or summary match (full-text). The score blends relevance, how soon, distance, confidence and
free. A mood vector (app/embed.py) ranks candidates by meaning: it replaces keyword relevance, never the filters.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

CONFIDENCE_RANK = {"unconfirmed": 0, "corroborated": 1, "official": 2}
CONFIDENCE_SCORE = {"official": 1.0, "corroborated": 0.7, "unconfirmed": 0.3}
WEIGHTS = {"relevance": 0.35, "soon": 0.20, "distance": 0.20, "confidence": 0.15, "free": 0.10}
MOOD_WEIGHTS = {"relevance": 0.70, "soon": 0.10, "distance": 0.08, "confidence": 0.07, "free": 0.05}     # a mood is the point of the question
MAX_PER_VENUE = 2
LONG_RUN = timedelta(days=7)
LONG_RUN_PENALTY = 0.15       # an exhibit that has run for weeks is "on" every day: it must not crowd out one-night events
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
    mood_vector: list[float] | None = None    # embedding of the mood text or of a mood board (same model as app/embed.py)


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
    similarity, order = "NULL::float8", "e.start_at"
    if q.mood_vector is not None:                             # the closest by meaning go into the candidate pool first
        from app.embed import literal
        params["mood"] = literal(q.mood_vector)
        similarity = "1 - (e.embedding OPERATOR(public.<=>) CAST(:mood AS public.vector))"
        order = "e.embedding OPERATOR(public.<=>) CAST(:mood AS public.vector) NULLS LAST, e.start_at"
    sql = (f"SELECT e.*, {rank} AS text_rank, {similarity} AS similarity "
           f"FROM events.seatall_events e WHERE {' AND '.join(where)} ORDER BY {order} LIMIT :n")
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings()]


def score(row: dict, q: Query, lo: datetime, mood_range: tuple[float, float] | None = None) -> tuple[float, float | None]:
    """(score 0..1, distance in km or None). `mood_range` = (lowest, highest) similarity among the candidates."""
    km = None
    if q.lat is not None and q.lng is not None and row["lat"] is not None:
        km = _km(q.lat, q.lng, row["lat"], row["lng"])
    relevance = min(1.0, float(row["text_rank"] or 0) * 4) if q.keywords else 0.5
    if q.mood_vector is not None:
        sim = row.get("similarity")
        low, high = mood_range or (0.0, 1.0)
        mood = 0.5 if sim is None else (float(sim) - low) / (high - low) if high > low else 0.5     # no vector yet: neutral
        relevance = max(relevance, mood) if q.keywords else mood
    days = max(0.0, (max(row["start_at"], lo) - lo).total_seconds() / 86400)
    soon = 1.0 / (1.0 + days / 7.0)
    if q.lat is None:
        distance = 0.5
    elif km is None:
        distance = 0.4                                        # unknown place: neither rewarded nor shut out
    else:
        distance = 1.0 - min(km / (q.radius_km or 5.0), 1.0)
    free = 1.0 if row["is_free"] else 0.0
    weights = MOOD_WEIGHTS if q.mood_vector is not None else WEIGHTS
    total = (weights["relevance"] * relevance + weights["soon"] * soon + weights["distance"] * distance
             + weights["confidence"] * CONFIDENCE_SCORE[row["confidence"]] + weights["free"] * free)
    if row.get("end_at") and (row["end_at"] - row["start_at"]) > LONG_RUN and not q.keywords:
        total -= LONG_RUN_PENALTY
    return total, km


def search(engine: Engine, q: Query) -> list[dict]:
    lo, _ = _bounds(q)
    scored, pool = [], candidates(engine, q)
    sims = [float(r["similarity"]) for r in pool if r.get("similarity") is not None]
    mood_range = (min(sims), max(sims)) if sims else None
    for row in pool:
        total, km = score(row, q, lo, mood_range)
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
            "similarity": None if row.get("similarity") is None else round(float(row["similarity"]), 3),
        })
        if len(picked) == q.limit:
            break
    return picked
