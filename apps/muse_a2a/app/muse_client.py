"""A2A client: ask a user's Muse agent for social events (Step 3).

The request is an A2A ``message:send`` body (HTTP+JSON binding, as PACT uses):
a ``message`` with a unique ``messageId``, ``role: ROLE_USER``, a text part
holding the prompt, and ``metadata`` with SeatAll's structured query. The reply
is expected to carry the events in a data part and a PACT receipt in
``metadata["pact.receipt"]``.
"""

import uuid
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app import mock_muse, pact
from app.config import Settings, get_settings
from app.connections import require_active_connection
from app.errors import A2AError
from app.schemas import A2AResponse, SocialEvent, SocialEventsResult
from app.store import JsonStore, get_store


EVENT_CATEGORIES = ("tech", "ai", "music")
EVENT_SOURCES = ("instagram", "threads")
EVENT_WINDOW_DAYS = 30
MAX_EVENTS = 20

EXTRACTION_PROMPT = (
    "Look through the posts, stories, and event invites in my linked Instagram and "
    "Threads accounts and find upcoming local tech, AI, or music events in or near "
    "{city} between {start} and {end}. For each event, return the title, category "
    "(tech, ai, or music), start time in ISO 8601, venue, city, source platform, a "
    "link to the source post, the account that posted it, and a one-line summary. "
    "Only read and report. Do not RSVP, buy tickets, follow accounts, or message anyone."
)


def gateway_url(settings: Settings, muse_agent_id: str) -> str:
    return settings.muse_gateway_url_template.format(muse_agent_id=muse_agent_id)


def build_extraction_payload(transaction_id: str, city: str, today: date | None = None) -> dict[str, Any]:
    """Build the A2A message that asks Muse for local tech, AI, and music events."""
    start = today or datetime.now(timezone.utc).date()
    end = start + timedelta(days=EVENT_WINDOW_DAYS)
    return {
        "message": {
            # A2A requires a unique messageId. Reusing the transaction id gives the
            # message, the request token (jti), the receipt, and the audit entry one key.
            "messageId": transaction_id,
            "role": "ROLE_USER",
            "parts": [{"text": EXTRACTION_PROMPT.format(city=city, start=start, end=end)}],
            "metadata": {
                "seatall.transactionId": transaction_id,
                "seatall.query": {
                    "intent": "read",
                    "categories": list(EVENT_CATEGORIES),
                    "location": city,
                    "window": {"start": start.isoformat(), "end": end.isoformat()},
                    "sources": list(EVENT_SOURCES),
                    "maxResults": MAX_EVENTS,
                },
            },
        }
    }


async def request_social_events_from_muse(
    user_id: str,
    *,
    store: JsonStore | None = None,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> SocialEventsResult:
    """Ask the user's Muse agent for upcoming events and record the exchange.

    Looks up the user's active connection, sends a PACT-authorized A2A request
    with a fresh UUIDv4 transaction id, verifies the signed receipt in the
    reply, and appends the exchange to the audit log. Failed exchanges are
    logged too, without any event data, and raised as ``A2AError``.

    ``store``, ``settings``, and ``http_client`` default to the app-wide
    instances; tests pass their own.
    """
    settings = settings or get_settings()
    store = store or get_store()
    connection = require_active_connection(store, user_id)
    city = store.get_user(user_id)["home_city"]

    transaction_id = str(uuid.uuid4())
    url = gateway_url(settings, connection.muse_agent_id)
    payload = build_extraction_payload(transaction_id, city)
    token = pact.mint_request_token(settings=settings, connection=connection, transaction_id=transaction_id)
    audit = {
        "type": "a2a.social_events",
        "user_id": user_id,
        "muse_agent_id": connection.muse_agent_id,
        "grant_id": connection.grant_id,
        "transaction_id": transaction_id,
        "gateway_url": url,
        "request": payload,
    }

    def fail(code: str, message: str, response_status: int | None = None) -> A2AError:
        """Log the failed exchange and return the error for the caller to raise."""
        store.append_audit(
            {
                **audit,
                "outcome": "failed",
                "response_status": response_status,
                "error": {"code": code, "message": message},
            }
        )
        return A2AError(502, code, message)

    async with (nullcontext(http_client) if http_client else _default_client(settings)) as client:
        try:
            response = await client.post(url, json=payload, headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as exc:
            raise fail("muse_unreachable", f"Could not reach the Muse gateway: {exc}") from exc

    if response.is_error:
        raise fail("muse_error", f"Muse gateway returned HTTP {response.status_code}.", response.status_code)

    try:
        reply = A2AResponse.model_validate(response.json())
        raw_events = reply.events_payload()
        receipt = reply.receipt()
        events = [SocialEvent.model_validate(event) for event in raw_events]
    except (ValueError, LookupError) as exc:  # bad JSON, wrong shape, or a missing part
        raise fail("invalid_muse_response", f"Muse returned an unexpected reply: {exc}", response.status_code) from exc

    try:
        receipt_claims = pact.verify_receipt(
            receipt.jws,
            receipt.claims,
            settings=settings,
            connection=connection,
            transaction_id=transaction_id,
            events=raw_events,
        )
    except A2AError as exc:
        raise fail(exc.code, exc.message, response.status_code) from exc

    entry = store.append_audit(
        {
            **audit,
            "outcome": "completed",
            "response_status": response.status_code,
            "event_count": len(raw_events),
            "events": raw_events,
            "signed_receipt": receipt.jws,
            "receipt_claims": receipt_claims,
        }
    )
    return SocialEventsResult(
        transaction_id=transaction_id,
        user_id=user_id,
        muse_agent_id=connection.muse_agent_id,
        event_count=len(events),
        events=events,
        signed_receipt=receipt.jws,
        receipt_claims=receipt_claims,
        audit_id=entry["audit_id"],
    )


def _default_client(settings: Settings) -> httpx.AsyncClient:
    transport = mock_muse.gateway_transport(settings) if settings.muse_gateway_mode == "simulated" else None
    return httpx.AsyncClient(transport=transport, timeout=settings.muse_timeout_seconds)
