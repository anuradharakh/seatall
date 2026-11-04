"""Muse in Postgres: the events Muse sent (events.muse_events) and the log of every delivery (events.muse_deliveries).

Every delivery comes from one sender, `muse` (settings.SENDER). Rows from before that (user_001 ... user_004, when each
person had a URL) stay; the compile merges an old row and a new one for the same event into one seatall event.
An event is identified by (sender, title, date), so the same event sent twice is skipped. Rejected deliveries are logged
without a body.
"""

import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from app.landing import save_source_rows

CHICAGO = ZoneInfo("America/Chicago")


def event_id(user_ref: str, event: dict) -> str:
    key = f"{user_ref}|{event['title'].casefold()}|{event.get('start_date')}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _start_at(event: dict) -> datetime | None:
    if event.get("starts_at"):
        return datetime.fromisoformat(event["starts_at"])
    if event.get("start_date"):
        return datetime.fromisoformat(event["start_date"]).replace(tzinfo=CHICAGO)
    return None


def landing_row(user_ref: str, delivery_id: str, event: dict) -> dict:
    return {
        "event_id": event_id(user_ref, event), "delivery_id": delivery_id, "user_ref": user_ref, "title": event["title"],
        "category": event.get("category"), "start_at": _start_at(event), "venue_name": event.get("venue"), "city": event.get("city"),
        "source_platform": event.get("source_platform"), "source_url": event.get("source_url"),
        "raw": {**event, "_event_id": event_id(user_ref, event)},      # the compile reads this: it must not need the user
    }


def save_delivery(engine: Engine, user_ref: str, delivery: dict, events: list[dict]) -> dict:
    """Store new events and log the delivery. Returns {delivery_id, saved: [events], duplicates: [events]}."""
    with engine.begin() as conn:
        delivery_id = str(conn.execute(text("SELECT gen_random_uuid()")).scalar_one())
        ids = [event_id(user_ref, e) for e in events]
        known = {r[0] for r in conn.execute(text("SELECT event_id FROM events.muse_events WHERE event_id = ANY(:ids)"), {"ids": ids})}
    saved, duplicates, seen = [], [], set(known)
    for event, eid in zip(events, ids):
        (duplicates if eid in seen else saved).append(event)
        seen.add(eid)
    save_source_rows(engine, "muse_events", [landing_row(user_ref, delivery_id, e) for e in saved])
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO events.muse_deliveries (delivery_id, user_ref, outcome, format, content_type, user_agent, raw_body, "
            "invalid_events, event_ids, duplicates) VALUES (:d, :u, 'accepted', :f, :ct, :ua, :raw, CAST(:inv AS jsonb), :ids, :dup)"),
            {"d": delivery_id, "u": user_ref, "f": delivery.get("format"), "ct": delivery.get("content_type"),
             "ua": delivery.get("user_agent"), "raw": delivery.get("raw_body"),
             "inv": json.dumps(delivery.get("invalid_events") or []), "ids": [event_id(user_ref, e) for e in saved], "dup": len(duplicates)})
    return {"delivery_id": delivery_id, "saved": saved, "duplicates": duplicates}


def log_rejection(engine: Engine, delivery: dict) -> None:
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO events.muse_deliveries (user_ref, outcome, reason, content_type, user_agent) "
            "VALUES (:u, 'rejected', :r, :ct, :ua)"),
            {"u": delivery.get("user_ref"), "r": delivery.get("reason"), "ct": delivery.get("content_type"), "ua": delivery.get("user_agent")})


def events_for(engine: Engine, user_ref: str) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT event_id, delivery_id, title, category, start_at, venue_name AS venue, city, source_platform, source_url, raw, "
            "first_seen_at AS received_at FROM events.muse_events WHERE user_ref = :u ORDER BY first_seen_at, title"), {"u": user_ref}).mappings()]


def deliveries_for(engine: Engine, user_ref: str, limit: int = 20) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT delivery_id, received_at, user_ref, outcome, reason, format, content_type, raw_body, invalid_events, event_ids, duplicates "
            "FROM events.muse_deliveries WHERE user_ref = :u ORDER BY received_at DESC LIMIT :n"), {"u": user_ref, "n": limit}).mappings().all()
    return [dict(r) for r in reversed(rows)]

