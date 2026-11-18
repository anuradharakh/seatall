"""Search the stored events: what's on, from the table apps/events fills (schema `events`, `seatall_events`).

The agent's `search_events` tool calls this. It connects as the read-only role `events_reader` (EVENTS_READER_DATABASE_URL: SELECT
on seatall_events and nothing else), so a bug here can read events and can do nothing more. Nothing is fetched from any provider:
questions read only the table. Filters are exact (date window, free, category, area); keywords and a mood only rank. The query
logic mirrors apps/events/app/retrieval.py (the reference); the two apps have separate virtualenvs, so it is kept small here.

Nothing personal goes into a query: dates, filters, keywords and the mood words only.
"""

import logging
import math
import re
import os
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text

from app.services.clock import VENUE_TZ

log = logging.getLogger(__name__)

LOCAL_READER_URL = "postgresql+psycopg://events_reader:events_reader@localhost:5432/seatall"
EMBEDDING_MODEL = os.getenv("EVENTS_EMBEDDING_MODEL", "gemini-embedding-2-preview")     # the model apps/events embeds with
DIMENSIONS = 768
CATEGORIES = {"music", "comedy_theatre", "food_drink", "festival_celebration", "arts_culture", "sports", "social", "family", "other"}
CONFIDENCE_RANK = {"unconfirmed": 0, "corroborated": 1, "official": 2}
CONFIDENCE_SCORE = {"official": 1.0, "corroborated": 0.7, "unconfirmed": 0.3}
SOURCE_LABELS = {"seatgeek": "SeatGeek", "choose_chicago": "Choose Chicago", "grok": "a post on X", "luma": "Luma", "muse": "a friend's saved post",
                 "demo": "SeatAll demo data"}       # apps/events/scripts/seed_demo.py, local machines only
MAX_PER_VENUE = 2
LONG_RUN = timedelta(days=7)
LONG_RUN_PENALTY = 0.15
CANDIDATES = 200
# relevance, soon, confidence, free. With a mood, meaning decides: soon and confidence only break near-ties (soon cut from 0.10,
# free from 0.08 to 0 on 2026-11-17: they pushed free, soon work events above real matches; evals/events). Without a mood
# there is nothing to match, so soon and free carry more.
MOOD_WEIGHTS = (0.90, 0.03, 0.05, 0.00)
PLAIN_WEIGHTS = (0.40, 0.25, 0.20, 0.15)


class EventsUnavailable(Exception):
    """The events table could not be read (the message never holds a password)."""


def reader_url() -> str:
    url = os.getenv("EVENTS_READER_DATABASE_URL") or LOCAL_READER_URL
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url.replace("postgresql://", "postgresql+psycopg://", 1) if url.startswith("postgresql://") else url


@lru_cache(maxsize=1)
def _engine():
    return create_engine(reader_url(), pool_size=2, max_overflow=2, pool_pre_ping=True)      # at most 4 connections (the default overflow is 10)


def embed_mood(words: str) -> list[float] | None:
    """The mood as a vector in the same space as the stored events (None if the embedding service is not reachable: then the
    mood is used as plain keywords)."""
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(vertexai=True, project=os.getenv("GCP_PROJECT_ID"), location=os.getenv("GCP_LOCATION", "us-central1"))
        values = client.models.embed_content(model=EMBEDDING_MODEL, contents=words,
                                             config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS)).embeddings[0].values
        norm = math.sqrt(sum(v * v for v in values))
        return [v / norm for v in values] if norm else None
    except Exception as exc:                                    # no login, offline, quota...
        log.warning("mood embedding unavailable (%s)", type(exc).__name__)
        return None


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{v:.7g}" for v in vector) + "]"


def window(start: date | None, end: date | None, today: date) -> tuple[date, date]:
    """The days to search: never before tomorrow (what's over or on today is not offered), default the next two weeks."""
    first = max(start or today + timedelta(days=1), today + timedelta(days=1))
    last = max(end or first + timedelta(days=13), first)
    return first, min(last, first + timedelta(days=90))


def is_run(start: datetime, end: datetime | None) -> bool:
    """An exhibit or other event that is open over several days (not a show with a start time)."""
    return bool(end) and (end - start) > timedelta(days=1)


def until_text(end: datetime | None, tz: str) -> str | None:
    """"Nov 29": the last day of a run."""
    if not end:
        return None
    local = end.astimezone(ZoneInfo(tz))
    return f"{local:%b} {local.day}"


def when_text(start: datetime, end: datetime | None, all_day: bool, tz: str, now: datetime | None = None) -> str:
    local = start.astimezone(ZoneInfo(tz))
    day = f"{local:%a %b} {local.day}"
    if is_run(start, end) or (end and end.astimezone(ZoneInfo(tz)).date() > local.date()):
        if start <= (now or datetime.now(ZoneInfo(tz))):         # already open: "from Wed Oct 28" reads as a date in the past
            return f"Open now, through {until_text(end, tz)} (open on several days)"
        return f"{day} to {until_text(end, tz)} (open on several days)"
    if all_day:
        return f"{day} (time not listed)"
    return f"{day}, {local.hour % 12 or 12}:{local:%M} {'AM' if local.hour < 12 else 'PM'}"


_SMALL = {"the", "a", "an", "and", "of", "at", "in", "on", "to", "for", "with", "night", "event", "show"}


def mentions(event: dict, keywords: str) -> bool:
    """Whether an event is about these keywords: every word that carries meaning (not "the", "night", "show") is in
    its title, summary or venue. For telling "nothing by that name" apart from a ranked list of other things."""
    words = [w for w in re.findall(r"[a-z0-9']+", keywords.lower()) if len(w) > 1 and w not in _SMALL]
    text = " ".join(str(event.get(k) or "") for k in ("title", "summary", "venue")).lower()
    return all(w in text for w in words)       # no word that carries meaning: nothing to tell apart


def _score(row: dict, lo: datetime, mood: bool, keywords: bool, similar: tuple[float, float] | None) -> float:
    relevance = 0.5
    if keywords:
        relevance = min(1.0, float(row["text_rank"] or 0) * 4)
    if mood and row["similarity"] is not None and similar:
        low, high = similar
        rank = (float(row["similarity"]) - low) / (high - low) if high > low else 0.5
        relevance = max(relevance, rank) if keywords else rank
    days = max(0.0, (max(row["start_at"], lo) - lo).total_seconds() / 86400)
    soon = 1.0 / (1.0 + days / 7.0)
    weights = MOOD_WEIGHTS if mood else PLAIN_WEIGHTS
    total = (weights[0] * relevance + weights[1] * soon + weights[2] * CONFIDENCE_SCORE[row["confidence"]]
             + weights[3] * (1.0 if row["is_free"] else 0.0))
    # An exhibit that has run for weeks is "on" every day, so it always looks soonest: it must not push out the one-night
    # things people usually mean by "this weekend" (they still show when little else matches, and when asked for by name).
    if row["end_at"] and (row["end_at"] - row["start_at"]) > LONG_RUN and not keywords:
        total -= LONG_RUN_PENALTY
    return total


def search(*, start: date | None = None, end: date | None = None, free_only: bool = False, categories: list[str] | None = None,
           keywords: str = "", area: str = "", mood: str = "", limit: int = 6, today: date | None = None,
           engine=None, embed=None) -> dict:
    """{count, window, events, notes}. `events` are plain dicts ready for the agent; `notes` say what was relaxed."""
    tz = ZoneInfo(VENUE_TZ)
    today = today or datetime.now(tz).date()
    first, last = window(start, end, today)
    lo = datetime.combine(first, time.min, tzinfo=tz)
    hi = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz)
    categories = [c for c in (categories or []) if c in CATEGORIES]
    vector = (embed or embed_mood)(mood) if mood.strip() else None
    notes = []
    if mood.strip() and vector is None:
        keywords, notes = f"{keywords} {mood}".strip(), ["The mood could not be matched by meaning right now, so its words were used as keywords."]
    rows = _candidates(engine or _engine(), lo, hi, free_only, categories, keywords, area.strip(), vector)
    if area.strip() and not rows:
        rows = _candidates(engine or _engine(), lo, hi, free_only, categories, keywords, "", vector)
        notes.append(f"Nothing was listed in or near {area.strip()} for those days, so these are from all of Chicago.")
    sims = [float(r["similarity"]) for r in rows if r["similarity"] is not None]
    similar = (min(sims), max(sims)) if sims else None
    scored = sorted(((_score(r, lo, vector is not None, bool(keywords.strip()), similar), r["start_at"], r) for r in rows),
                    key=lambda t: (-t[0], t[1]))
    events, series, venues = [], set(), {}
    for _, _, row in scored:
        if row["series_key"] and row["series_key"] in series:
            continue                                            # a run of days is one entry
        venue = (row["venue_name"] or "").lower()
        if venue and venues.get(venue, 0) >= MAX_PER_VENUE:
            continue                                            # not six shows from one room
        if row["series_key"]:
            series.add(row["series_key"])
        venues[venue] = venues.get(venue, 0) + 1
        events.append(_present(row))
        if len(events) == limit:
            break
    return {"count": len(events), "window": {"from": first.isoformat(), "to": last.isoformat()}, "events": events, "notes": notes}


def _candidates(engine, lo: datetime, hi: datetime, free_only: bool, categories: list[str], keywords: str, area: str, vector) -> list[dict]:
    where = ["e.status = 'active'", "COALESCE(e.end_at, e.start_at) >= :lo", "e.start_at < :hi"]
    params = {"lo": lo, "hi": hi, "n": CANDIDATES, "kw": keywords.strip()}
    if categories:
        where.append("e.category = ANY(:cats)")
        params["cats"] = categories
    if free_only:
        where.append("e.is_free IS TRUE")
    if area:
        where.append("(e.neighborhood ILIKE :area OR e.venue_name ILIKE :area OR e.address ILIKE :area)")
        params["area"] = f"%{area}%"
    rank = "ts_rank_cd(e.search_text, websearch_to_tsquery('english', :kw), 32)" if params["kw"] else "0"
    similarity, order = "NULL::float8", "e.start_at"
    if vector is not None:                                      # the closest in meaning enter the candidate pool first
        params["mood"] = _vector_literal(vector)
        similarity = "1 - (e.embedding OPERATOR(public.<=>) CAST(:mood AS public.vector))"
        order = "e.embedding OPERATOR(public.<=>) CAST(:mood AS public.vector) NULLS LAST, e.start_at"
    sql = (f"SELECT e.id, e.title, e.category, e.start_at, e.end_at, e.all_day, e.timezone, e.venue_name, e.neighborhood, e.address, "
           f"e.price_text, e.is_free, e.url, e.summary, e.confidence, e.sources, e.series_key, {rank} AS text_rank, {similarity} AS similarity "
           f"FROM events.seatall_events e WHERE {' AND '.join(where)} ORDER BY {order} LIMIT :n")
    try:
        with engine.connect() as conn:
            return [dict(r) for r in conn.execute(text(sql), params).mappings()]
    except Exception as exc:
        log.warning("events table unreadable (%s)", type(exc).__name__)
        raise EventsUnavailable("The events list isn't reachable right now.") from None


def get_event(event_id: str, engine=None) -> dict | None:
    """One stored event by its id (as `search` gave it), or None. Same read-only role."""
    sql = ("SELECT e.id, e.title, e.category, e.start_at, e.end_at, e.all_day, e.timezone, e.venue_name, e.neighborhood, e.address, "
           "e.price_text, e.is_free, e.url, e.summary, e.confidence, e.sources, e.series_key "
           "FROM events.seatall_events e WHERE e.id = CAST(:id AS uuid) AND e.status = 'active'")
    try:
        with (engine or _engine()).connect() as conn:
            row = conn.execute(text(sql), {"id": event_id}).mappings().first()
    except Exception as exc:                                    # includes a malformed id
        log.warning("event %s unreadable (%s)", str(event_id)[:40], type(exc).__name__)
        return None
    return dict(row) if row else None


def present(row: dict) -> dict:
    """The agent-facing shape of a stored event (also what a plan option keeps)."""
    return _present(row)


def _present(row: dict) -> dict:
    confirmed = row["confidence"] != "unconfirmed"
    sources = [SOURCE_LABELS.get(s, s) for s in (row["sources"] or [])]
    return {
        "id": str(row["id"]), "title": row["title"], "category": row["category"],
        "when": when_text(row["start_at"], row["end_at"], row["all_day"], row["timezone"] or VENUE_TZ),
        "ongoing": is_run(row["start_at"], row["end_at"]), "until": until_text(row["end_at"], row["timezone"] or VENUE_TZ) if is_run(row["start_at"], row["end_at"]) else None,
        "venue": row["venue_name"], "neighborhood": row["neighborhood"], "address": row["address"],
        "price": "Free" if row["is_free"] else row["price_text"], "is_free": row["is_free"],
        "summary": row["summary"], "link": row["url"], "listed_by": sources,
        "start_at": row["start_at"].isoformat(), "end_at": row["end_at"].isoformat() if row["end_at"] else None, "all_day": row["all_day"],
        "confirmed": confirmed,
        **({} if confirmed else {"caution": "Seen only in a post, not on an official listing: say it is unconfirmed and to check the link."}),
    }
