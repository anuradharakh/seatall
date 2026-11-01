"""Write events: merge what several providers say about the same event into one row.

An event is found by (source, source_id) first, then by its dedupe key. Each field has a provider priority
(lower number wins): a value from a better source for that field replaces the stored one, a worse source only
fills blanks, and a source may always refresh what it said itself. Confidence only goes up: official beats
corroborated beats unconfirmed, and two different sources agreeing make it at least corroborated.
"""

import json
from datetime import date, datetime, timezone

from sqlalchemy import Engine, text

from app.events import Event
from app.match import same_event

# Lower index wins. Exact times and prices come from the ticket sellers first; "free" from Choose Chicago first.
_TIME = ("seatgeek", "luma", "choose_chicago", "grok", "muse")
FIELD_PRIORITY = {
    "start_at": _TIME, "end_at": _TIME, "all_day": _TIME,
    "price_text": _TIME, "price_min_cents": _TIME,
    "is_free": ("choose_chicago", "luma", "seatgeek", "grok", "muse"),
    "summary": ("grok", "choose_chicago", "luma", "seatgeek", "muse"),
    "venue_name": _TIME, "address": _TIME, "neighborhood": _TIME, "lat": _TIME, "lng": _TIME,
    "url": _TIME, "image_url": _TIME, "category": _TIME,
    "series_key": ("choose_chicago", "luma", "seatgeek", "grok", "muse"),
}
# The landing table of each source (the link from a source row to its compiled event lives there).
SOURCE_TABLES = {"grok": "grok_events", "seatgeek": "seatgeek_events", "choose_chicago": "chicago_events",
                 "luma": "luma_events", "muse": "muse_events"}
CONFIDENCE_RANK = {"unconfirmed": 0, "corroborated": 1, "official": 2}
_COLUMNS = ["title", *FIELD_PRIORITY]


def _rank(field: str, source: str) -> int:
    order = FIELD_PRIORITY[field]
    return order.index(source) if source in order else len(order)


def _confidence(current: str | None, incoming: str, source_count: int) -> str:
    best = max(current or "unconfirmed", incoming, key=CONFIDENCE_RANK.__getitem__)
    if source_count >= 2 and CONFIDENCE_RANK[best] < CONFIDENCE_RANK["corroborated"]:
        best = "corroborated"
    return best


def _find(conn, event: Event):
    """The compiled event this source row already became (by its link), else the one with the same dedupe key."""
    table = SOURCE_TABLES.get(event.source)
    if table:
        row = conn.execute(text(
            f"SELECT e.* FROM events.seatall_events e JOIN events.{table} s ON s.seatall_event_id = e.id WHERE s.event_id = :i"),
            {"i": event.source_id}).mappings().first()
        if row:
            return row
    row = conn.execute(text("SELECT * FROM events.seatall_events WHERE dedupe_key = :k"), {"k": event.key}).mappings().first()
    return row or _find_similar(conn, event)


def _find_similar(conn, event: Event):
    """Another source's listing of the same event: same Chicago day, same place, similar title (app/match.py).
    A compiled event that already has this source in it is a different listing, never a match."""
    if not event.venue_name:
        return None
    candidates = conn.execute(text(
        "SELECT * FROM events.seatall_events WHERE (start_at AT TIME ZONE 'America/Chicago')::date = "
        "(CAST(:start AS timestamptz) AT TIME ZONE 'America/Chicago')::date AND venue_name IS NOT NULL AND NOT (:source = ANY(sources)) "
        "ORDER BY created_at, id"), {"start": event.start_at, "source": event.source}).mappings().all()
    mine = {"title": event.title, "venue_name": event.venue_name, "lat": event.lat, "lng": event.lng}
    return next((c for c in candidates if same_event(mine, c)), None)


def _insert(conn, event: Event) -> str:
    values = {c: getattr(event, c) for c in _COLUMNS}
    values.update(dedupe_key=event.key, confidence=event.confidence, timezone=event.timezone,
                  sources=[event.source], source_count=1)
    cols = list(values)
    return str(conn.execute(text(
        f"INSERT INTO events.seatall_events ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) RETURNING id"), values).scalar_one())


def _merge(conn, existing, event: Event) -> bool:
    """Update the stored event from `event`; True if anything changed."""
    sources = list(existing["sources"] or [])
    changes = {}
    for field in FIELD_PRIORITY:
        new, old = getattr(event, field), existing[field]
        if new is None or new == old:
            continue
        best_existing = min((_rank(field, s) for s in sources), default=99)
        if old is None or _rank(field, event.source) <= best_existing:
            changes[field] = new
    all_sources = sorted(set(sources) | {event.source})
    if all_sources != sources:
        changes["sources"], changes["source_count"] = all_sources, len(all_sources)
    confidence = _confidence(existing["confidence"], event.confidence, len(all_sources))
    if confidence != existing["confidence"]:
        changes["confidence"] = confidence
    if existing["status"] == "past" and event.start_at >= datetime.now(timezone.utc):
        changes["status"] = "active"
    changes_with_seen = {**changes, "last_seen": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)}
    sets = ", ".join(f"{c} = :{c}" for c in changes_with_seen)
    conn.execute(text(f"UPDATE events.seatall_events SET {sets} WHERE id = :id"), {**changes_with_seen, "id": existing["id"]})
    return bool(changes)


def upsert_events_with_ids(engine: Engine, events: list[Event]) -> tuple[dict, dict]:
    """Save a batch in one transaction. Returns (counts, ids): counts of inserted, updated (something changed or a
    new source joined) and skipped, and ids = {(source, source_id): compiled event id} for linking the source rows."""
    counts, ids = {"inserted": 0, "updated": 0, "skipped": 0}, {}
    with engine.begin() as conn:
        for event in events:
            existing = _find(conn, event)
            if existing is None:
                ids[(event.source, event.source_id)] = _insert(conn, event)
                counts["inserted"] += 1
                continue
            ids[(event.source, event.source_id)] = str(existing["id"])
            counts["updated" if _merge(conn, existing, event) else "skipped"] += 1
    return counts, ids


def upsert_events(engine: Engine, events: list[Event]) -> dict:
    """Same as upsert_events_with_ids, counts only."""
    return upsert_events_with_ids(engine, events)[0]


def delete_expired(engine: Engine, earliest: date) -> int:
    """Delete events that are over before `earliest` (Chicago date: today and earlier when `earliest` is tomorrow);
    their landing rows keep the raw data and lose only the link. A multi-day event still running stays. Returns how many were deleted."""
    with engine.begin() as conn:
        return conn.execute(text(
            "DELETE FROM events.seatall_events WHERE (COALESCE(end_at, start_at) AT TIME ZONE 'America/Chicago')::date < :earliest"),
            {"earliest": earliest}).rowcount


def delete_orphans(engine: Engine) -> int:
    """Delete compiled events that no landing row points at any more (a row that was compiled alone and later folded into a
    series or merged into another event). Compiled events come only from landing rows, so nothing else can need them."""
    links = " UNION ALL ".join(f"SELECT seatall_event_id FROM events.{t} WHERE seatall_event_id IS NOT NULL" for t in SOURCE_TABLES.values())
    with engine.begin() as conn:
        return conn.execute(text(f"DELETE FROM events.seatall_events WHERE id NOT IN ({links})")).rowcount


def start_run(engine: Engine, source: str, window_start: date | None, window_end: date | None) -> str:
    with engine.begin() as conn:
        return str(conn.execute(text(
            "INSERT INTO events.ingest_runs (source, window_start, window_end) VALUES (:s, :a, :b) RETURNING id"),
            {"s": source, "a": window_start, "b": window_end}).scalar_one())


def finish_run(engine: Engine, run_id: str, fetched: int, counts: dict, cost_usd: float | None = None, error: str | None = None,
               calls: int = 0, failed_calls: int = 0, details: dict | None = None) -> None:
    status = "failed" if error else ("partial" if failed_calls else "ok")
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE events.ingest_runs SET finished_at = now(), fetched = :f, inserted = :i, updated = :u, skipped = :k, "
            "estimated_cost_usd = :c, error = :e, calls = :calls, failed_calls = :failed, status = :status, "
            "details = CAST(:details AS jsonb) WHERE id = :id"),
            {"f": fetched, "i": counts.get("inserted", 0), "u": counts.get("updated", 0), "k": counts.get("skipped", 0),
             "c": cost_usd, "e": (error or None) and error[:500], "calls": calls, "failed": failed_calls, "status": status,
             "details": json.dumps(details or {}, default=str), "id": run_id})


from app.landing import save_source_rows  # noqa: E402,F401  (kept here so callers use one module: store.save_source_rows)
