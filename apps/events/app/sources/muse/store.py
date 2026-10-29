"""Muse in Postgres: the events a user's Muse sent (events.muse_events) and the log of every delivery (events.muse_deliveries).

An event is identified by (user, title, date), so the same event sent twice is skipped and two users sharing one event
each keep their own row (the compile merges them into one seatall event). Rejected deliveries are logged without a body.
"""

import hashlib
import json
import secrets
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
            {"u": delivery.get("user_id"), "r": delivery.get("reason"), "ct": delivery.get("content_type"), "ua": delivery.get("user_agent")})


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


# --- webhook tokens: shown once, kept as SHA-256 hashes -------------------------------------------------

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(engine: Engine, user_ref: str) -> str:
    """A new token for the user, replacing any old one (the old URL stops working). Returns it: this is the only time it is visible."""
    token = secrets.token_urlsafe(24)
    save_token_hash(engine, user_ref, _hash(token))
    return token


def import_token(engine: Engine, user_ref: str, token: str) -> None:
    """Keep a token that already exists elsewhere (the old local file) so URLs already pasted into Muse keep working."""
    save_token_hash(engine, user_ref, _hash(token))


def save_token_hash(engine: Engine, user_ref: str, token_hash: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO events.muse_tokens (user_ref, token_hash) VALUES (:u, :h) "
            "ON CONFLICT (user_ref) DO UPDATE SET token_hash = EXCLUDED.token_hash, created_at = now()"), {"u": user_ref, "h": token_hash})


def user_for_token(engine: Engine, token: str | None) -> str | None:
    if not token:
        return None
    with engine.connect() as conn:
        return conn.execute(text("SELECT user_ref FROM events.muse_tokens WHERE token_hash = :h"), {"h": _hash(token)}).scalar_one_or_none()


def revoke_token(engine: Engine, user_ref: str) -> bool:
    with engine.begin() as conn:
        return conn.execute(text("DELETE FROM events.muse_tokens WHERE user_ref = :u"), {"u": user_ref}).rowcount > 0


def users_with_tokens(engine: Engine) -> set[str]:
    with engine.connect() as conn:
        return {r[0] for r in conn.execute(text("SELECT user_ref FROM events.muse_tokens"))}
