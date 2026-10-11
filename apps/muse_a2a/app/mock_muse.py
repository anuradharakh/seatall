"""Simulated Meta Muse: the consent service and the per-user A2A gateway.

Nothing here talks to Meta. It plays the other side so the whole flow can run
offline:

* ``mint_mock_grant`` stands in for Meta's consent screen and issues the PACT
  grant token a Muse agent presents at ``POST /v1/a2a/connect``.
* ``handle_gateway_request`` stands in for a user's Muse A2A gateway. It checks
  our request token, returns sample events, and signs a PACT receipt.

All tokens are HS256-signed with the dev secrets in ``Settings``.
"""

import hashlib
import json
import random
import time
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import httpx
import jwt

from app.config import REQUIRED_SCOPES, SOCIAL_FEED_READ, Settings
from app.pact import MAX_REQUEST_TOKEN_LIFETIME_SECONDS, MOCK_ALGORITHM, result_hash
from app.schemas import DEFAULT_MOCK_GRANT_TTL_SECONDS


CHICAGO_TIME = timezone(timedelta(hours=-5))  # a fixed offset is fine for sample data

# (category, title, venue, platform, account, days from today, local start hour)
_SAMPLE_EVENTS = (
    ("ai", "AI Builders Night: Shipping LLM Agents", "West Loop Innovation Hub", "instagram", "aibuilders.chi", 5, 18),
    ("tech", "Open Source Saturday Hack Session", "Hyde Park Tech Commons", "threads", "hpcodeclub", 9, 11),
    ("music", "Late Set: Chicago House Revival", "Pilsen Sound Lab", "instagram", "pilsensoundlab", 3, 22),
    ("ai", "Computer Vision Reading Group", "River North Studio", "threads", "cv.readinggroup", 12, 18),
    ("music", "Indie Showcase: Four Local Bands", "Lakeview Music Room", "instagram", "lakeviewmusicroom", 7, 20),
    ("tech", "Startup Demo Day: Fall Cohort", "Fulton Market Hall", "instagram", "fultonfounders", 15, 17),
)
_POST_URLS = {
    "instagram": "https://www.instagram.com/p/{post_id}/",
    "threads": "https://www.threads.net/@{account}/post/{post_id}",
}


def mint_mock_grant(
    settings: Settings,
    muse_agent_id: str,
    *,
    scopes: Sequence[str] = REQUIRED_SCOPES,
    ttl_seconds: int = DEFAULT_MOCK_GRANT_TTL_SECONDS,
    issuer: str | None = None,
    audience: str | None = None,
) -> str:
    """Issue a PACT grant token the way Meta's consent flow would."""
    now = int(time.time())
    claims = {
        "iss": issuer or settings.muse_issuer,
        "sub": muse_agent_id,
        "aud": audience or settings.agent_id,
        "iat": now,
        "exp": now + ttl_seconds,
        "scope": " ".join(scopes),
        "grant_id": f"mockgrant_{uuid4().hex}",
    }
    return jwt.encode(claims, settings.mock_pact_signing_key, algorithm=MOCK_ALGORITHM)


def gateway_transport(settings: Settings) -> httpx.MockTransport:
    """An httpx transport that answers A2A calls in-process instead of over the network."""
    return httpx.MockTransport(lambda request: handle_gateway_request(request, settings))


def handle_gateway_request(request: httpx.Request, settings: Settings) -> httpx.Response:
    """Answer one A2A ``message:send`` call the way a Muse gateway might."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme != "Bearer" or not token:
        return _a2a_error(401, "UNAUTHENTICATED", "Missing bearer request token.")
    try:
        claims = jwt.decode(
            token,
            settings.agent_signing_key,
            algorithms=[MOCK_ALGORITHM],
            audience=settings.muse_issuer,
            issuer=settings.agent_id,
            options={"require": ["iss", "sub", "aud", "iat", "exp", "jti", "grant_id", "scope"]},
        )
    except jwt.PyJWTError as exc:
        return _a2a_error(401, "UNAUTHENTICATED", f"Request token rejected: {exc}")
    if claims["exp"] - claims["iat"] > MAX_REQUEST_TOKEN_LIFETIME_SECONDS:
        return _a2a_error(401, "UNAUTHENTICATED", "Request token lifetime exceeds 300 s.")
    if claims["sub"] not in str(request.url):
        return _a2a_error(403, "PERMISSION_DENIED", "Request token is for a different Muse agent.")
    if SOCIAL_FEED_READ not in claims["scope"].split():
        return _a2a_error(403, "PERMISSION_DENIED", f"Request token lacks {SOCIAL_FEED_READ}.")

    try:
        message = json.loads(request.content)["message"]
        has_text = any(str(part.get("text") or "").strip() for part in message["parts"])
        query = message.get("metadata", {}).get("seatall.query", {})
    except (ValueError, KeyError, TypeError, AttributeError):
        return _a2a_error(400, "INVALID_ARGUMENT", "Expected an A2A message with parts.")
    if not has_text or message.get("role") != "ROLE_USER" or message.get("messageId") != claims["jti"]:
        return _a2a_error(
            400,
            "INVALID_ARGUMENT",
            "Need a non-blank text part, role ROLE_USER, and messageId equal to the token jti.",
        )

    events = _sample_events(claims["sub"], query)
    receipt_claims = {
        # PACT §5.6 receipt claims.
        "grantId": claims["grant_id"],
        "user": claims["sub"],
        "pa": settings.muse_issuer,
        "brand": claims["iss"],
        "scopesUsed": [SOCIAL_FEED_READ],
        "actions": [{"tool": "social_feed.search_events"}],
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        # SeatAll extensions that bind the receipt to one request and one result.
        "transactionId": message["messageId"],
        "resultHash": result_hash(events),
    }
    receipt_jws = jwt.encode(receipt_claims, settings.mock_pact_signing_key, algorithm=MOCK_ALGORITHM)

    return httpx.Response(
        200,
        json={
            "message": {
                "messageId": f"r-{uuid4()}",
                "contextId": str(uuid4()),
                "role": "ROLE_AGENT",
                "parts": [
                    {"text": f"Found {len(events)} upcoming events in your linked accounts."},
                    {"data": {"events": events}, "mediaType": "application/json"},
                ],
                "metadata": {"pact.receipt": {"jws": receipt_jws, "claims": receipt_claims}},
            }
        },
    )


def _sample_events(muse_agent_id: str, query: dict[str, Any]) -> list[dict[str, Any]]:
    """A few upcoming events, picked the same way every time for a given agent."""
    categories = set(query.get("categories") or ("tech", "ai", "music"))
    city = query.get("location") or "Chicago, IL"
    pool = [row for row in _SAMPLE_EVENTS if row[0] in categories]
    rng = random.Random(muse_agent_id)
    today = datetime.now(CHICAGO_TIME).replace(minute=0, second=0, microsecond=0)

    events = []
    for category, title, venue, platform, account, days, hour in rng.sample(pool, k=min(4, len(pool))):
        event_id = "evt_" + hashlib.sha256(f"{muse_agent_id}:{title}".encode()).hexdigest()[:12]
        events.append(
            {
                "event_id": event_id,
                "title": title,
                "category": category,
                "starts_at": (today + timedelta(days=days)).replace(hour=hour).isoformat(),
                "venue_name": venue,
                "city": city,
                "source_platform": platform,
                "source_url": _POST_URLS[platform].format(account=account, post_id=f"MOCK{event_id[4:]}"),
                "source_author": f"@{account}",
                "summary": f"Spotted in a post by @{account} on {platform.title()}.",
                "confidence": round(rng.uniform(0.72, 0.97), 2),
            }
        )
    return sorted(events, key=lambda event: event["starts_at"])


def _a2a_error(code: int, status: str, message: str) -> httpx.Response:
    return httpx.Response(code, json={"error": {"code": code, "status": status, "message": message}})
