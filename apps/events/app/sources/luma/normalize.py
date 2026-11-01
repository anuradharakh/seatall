"""Turn Luma's search_events result into LumaEvent records.

Luma returns JSON inside a text block: {resolved_location, entries: [...]}, at most
10 entries ranked by relevance. See tests/fixtures/ for real examples.
"""

import json
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.sources.luma.errors import LumaToolError
from app.sources.luma.schemas import LumaEvent, SearchResult

MAX_EVENTS = 10    # Luma returns one page of at most 10
CURRENCY_SYMBOLS = {"usd": "$"}


def parse_result(result) -> tuple[str | None, list[dict]]:
    """(resolved location, raw entries) from a fastmcp CallToolResult."""
    texts = [block.text for block in result.content if getattr(block, "type", None) == "text"]
    if result.is_error:
        raise LumaToolError(" ".join(texts) or "Luma returned an error.")
    if not texts:
        raise LumaToolError("Luma's result has no text content.")
    try:
        body = json.loads(texts[0])
    except ValueError as exc:
        raise LumaToolError("Luma's result is not JSON.") from exc
    if not isinstance(body, dict) or not isinstance(body.get("entries"), list):
        raise LumaToolError("Luma's result has no 'entries' list.")
    resolved = body.get("resolved_location") or {}
    return resolved.get("formatted_address") or resolved.get("name"), body["entries"]


def _money(cents: int, currency: str | None) -> str:
    amount = f"{cents / 100:.2f}".removesuffix(".00")
    symbol = CURRENCY_SYMBOLS.get((currency or "").lower())
    return f"{symbol}{amount}" if symbol else f"{amount} {(currency or '').upper()}".strip()


def _price_text(is_free: bool | None, price: dict | None) -> str | None:
    if is_free:
        return "Free"
    if not price or price.get("cents") is None:
        return None    # Luma didn't say: unknown, not free
    text = _money(price["cents"], price.get("currency"))
    return f"{text} (pay what you want)" if price.get("is_flexible") else text


def normalize_event(raw: Any) -> LumaEvent | None:
    """One Luma entry as a LumaEvent; None if it lacks an id, title, URL or start time."""
    if not isinstance(raw, dict) or not all(raw.get(k) for k in ("api_id", "name", "url", "start_at")):
        return None
    geo = raw.get("geo_address_info") or {}
    shown = geo.get("mode") == "shown"
    point = geo.get("place_coordinate") or {}
    tickets = raw.get("ticket_info") or {}
    price = tickets.get("price") or None
    place_label = geo.get("address") if shown else None
    try:
        return LumaEvent(
            event_id=raw["api_id"],
            title=raw["name"],
            url=raw["url"],
            cover_url=raw.get("cover_url"),
            start_at=raw["start_at"],
            end_at=raw.get("end_at"),
            timezone=raw.get("timezone"),
            location_type=raw.get("location_type"),
            # Luma's `address` is usually the venue's name, but sometimes only a street.
            venue_name=place_label if place_label and not place_label[0].isdigit() else None,
            address=geo.get("full_address") if shown else None,
            address_hidden=geo.get("mode") == "obfuscated",
            neighborhood=geo.get("sublocality"),
            city=geo.get("city"),
            region=geo.get("region"),
            lat=point.get("latitude") if shown else None,
            lng=point.get("longitude") if shown else None,
            google_place_id=geo.get("place_id") if shown else None,
            hosts=[h["name"] for h in raw.get("hosts") or [] if isinstance(h, dict) and h.get("name")],
            guest_count=raw.get("guest_count"),
            is_free=tickets.get("is_free"),
            price_cents=price.get("cents") if price else None,
            currency=price.get("currency") if price else None,
            price_text=_price_text(tickets.get("is_free"), price),
            sold_out=tickets.get("is_sold_out"),
            spots_remaining=tickets.get("spots_remaining"),
            approval_required=tickets.get("require_approval"),
        )
    except ValidationError:
        return None


def select(events: list[LumaEvent], *, after: datetime, before: datetime, now: datetime,
           limit: int = MAX_EVENTS) -> list[LumaEvent]:
    """Upcoming events starting in [after, before), each once, soonest first."""
    seen: set[str] = set()
    kept = []
    for event in events:
        if event.event_id in seen or not (max(after, now) <= event.start_at < before):
            continue
        seen.add(event.event_id)
        kept.append(event)
    kept.sort(key=lambda e: e.start_at)
    return kept[:max(0, min(limit, MAX_EVENTS))]


def to_search_result(result, *, after: datetime, before: datetime, now: datetime,
                     limit: int = MAX_EVENTS) -> SearchResult:
    resolved, entries = parse_result(result)
    events = [e for e in (normalize_event(raw) for raw in entries) if e is not None]
    return SearchResult(resolved_location=resolved,
                        events=select(events, after=after, before=before, now=now, limit=limit))
