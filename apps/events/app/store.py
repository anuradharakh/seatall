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

FIELD_PRIORITY = {
    "start_at": ("seatgeek", "choose_chicago", "grok"),
    "end_at": ("seatgeek", "choose_chicago", "grok"),
    "all_day": ("seatgeek", "choose_chicago", "grok"),
    "price_text": ("seatgeek", "choose_chicago", "grok"),
    "price_min_cents": ("seatgeek", "choose_chicago", "grok"),
    "is_free": ("choose_chicago", "seatgeek", "grok"),
    "summary": ("grok", "choose_chicago", "seatgeek"),
    "venue_name": ("seatgeek", "choose_chicago", "grok"),
    "address": ("seatgeek", "choose_chicago", "grok"),
    "neighborhood": ("seatgeek", "choose_chicago", "grok"),
    "lat": ("seatgeek", "choose_chicago", "grok"),
    "lng": ("seatgeek", "choose_chicago", "grok"),
    "url": ("seatgeek", "choose_chicago", "grok"),
    "image_url": ("seatgeek", "choose_chicago", "grok"),
    "category": ("seatgeek", "choose_chicago", "grok"),
    "series_key": ("choose_chicago", "seatgeek", "grok"),
}
CONFIDENCE_RANK = {"unconfirmed": 0, "corroborated": 1, "official": 2}
_COLUMNS = ["title", *FIELD_PRIORITY]


def _rank(field: str, source: str) -> int:
    return FIELD_PRIORITY[field].index(source)


def _confidence(current: str | None, incoming: str, source_count: int) -> str:
    best = max(current or "unconfirmed", incoming, key=CONFIDENCE_RANK.__getitem__)
    if source_count >= 2 and CONFIDENCE_RANK[best] < CONFIDENCE_RANK["corroborated"]:
        best = "corroborated"
    return best


def _find(conn, event: Event):
    row = conn.execute(text(
        "SELECT e.* FROM events.seatall_events e JOIN events.event_sources s ON s.event_id = e.id "
        "WHERE s.source = :s AND s.source_id = :i"), {"s": event.source, "i": event.source_id}).mappings().first()
    return row or conn.execute(text("SELECT * FROM events.seatall_events WHERE dedupe_key = :k"), {"k": event.key}).mappings().first()


def _insert(conn, event: Event) -> str:
    values = {c: getattr(event, c) for c in _COLUMNS}
    values.update(dedupe_key=event.key, confidence=event.confidence, timezone=event.timezone)
    cols = list(values)
    return str(conn.execute(text(
        f"INSERT INTO events.seatall_events ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) RETURNING id"), values).scalar_one())


def _merge(conn, existing, event: Event) -> bool:
    """Update the stored event from `event`; True if anything changed."""
    sources = [r[0] for r in conn.execute(text("SELECT source FROM events.event_sources WHERE event_id = :e"), {"e": existing["id"]})]
    changes = {}
    for field in FIELD_PRIORITY:
        new, old = getattr(event, field), existing[field]
        if new is None or new == old:
            continue
        best_existing = min((_rank(field, s) for s in sources), default=99)
        if old is None or _rank(field, event.source) <= best_existing:
            changes[field] = new
    count = len(set(sources) | {event.source})
    confidence = _confidence(existing["confidence"], event.confidence, count)
    if confidence != existing["confidence"]:
        changes["confidence"] = confidence
    if existing["status"] == "past" and event.start_at >= datetime.now(timezone.utc):
        changes["status"] = "active"
    changes_with_seen = {**changes, "last_seen": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)}
    sets = ", ".join(f"{c} = :{c}" for c in changes_with_seen)
    conn.execute(text(f"UPDATE events.seatall_events SET {sets} WHERE id = :id"), {**changes_with_seen, "id": existing["id"]})
    return bool(changes)


def _record_source(conn, event_id: str, event: Event) -> bool:
    """Link the event to its source; True if this (source, source_id) is new."""
    row = conn.execute(text(
        "INSERT INTO events.event_sources (event_id, source, source_id, source_url, raw) "
        "VALUES (:e, :s, :i, :u, CAST(:r AS jsonb)) ON CONFLICT (source, source_id) DO UPDATE "
        "SET source_url = EXCLUDED.source_url, raw = EXCLUDED.raw, fetched_at = now() RETURNING (xmax = 0)"),
        {"e": event_id, "s": event.source, "i": event.source_id, "u": event.source_url, "r": json.dumps(event.raw, default=str)}).scalar_one()
    return bool(row)


def upsert_events(engine: Engine, events: list[Event]) -> dict:
    """Save a batch in one transaction. Returns counts: inserted, updated (something changed or a new source), skipped."""
    counts = {"inserted": 0, "updated": 0, "skipped": 0}
    with engine.begin() as conn:
        for event in events:
            existing = _find(conn, event)
            if existing is None:
                event_id = _insert(conn, event)
                _record_source(conn, event_id, event)
                counts["inserted"] += 1
                continue
            changed = _merge(conn, existing, event)
            new_source = _record_source(conn, str(existing["id"]), event)
            counts["updated" if changed or new_source else "skipped"] += 1
    return counts


def delete_expired(engine: Engine, earliest: date) -> int:
    """Delete events that are over before `earliest` (Chicago date: today and earlier when `earliest` is tomorrow);
    their sources go with them. A multi-day event still running stays. Returns how many were deleted."""
    with engine.begin() as conn:
        return conn.execute(text(
            "DELETE FROM events.seatall_events WHERE (COALESCE(end_at, start_at) AT TIME ZONE 'America/Chicago')::date < :earliest"),
            {"earliest": earliest}).rowcount


def start_run(engine: Engine, source: str, window_start: date | None, window_end: date | None) -> str:
    with engine.begin() as conn:
        return str(conn.execute(text(
            "INSERT INTO events.ingest_runs (source, window_start, window_end) VALUES (:s, :a, :b) RETURNING id"),
            {"s": source, "a": window_start, "b": window_end}).scalar_one())


def finish_run(engine: Engine, run_id: str, fetched: int, counts: dict, cost_usd: float | None = None, error: str | None = None) -> None:
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE events.ingest_runs SET finished_at = now(), fetched = :f, inserted = :i, updated = :u, skipped = :k, "
            "estimated_cost_usd = :c, error = :e WHERE id = :id"),
            {"f": fetched, "i": counts.get("inserted", 0), "u": counts.get("updated", 0), "k": counts.get("skipped", 0),
             "c": cost_usd, "e": (error or None) and error[:500], "id": run_id})
