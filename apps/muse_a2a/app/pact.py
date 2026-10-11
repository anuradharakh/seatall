"""PACT token handling on the business-agent side.

Three signed tokens move through the flow:

    grant token    Muse -> us, presented once at POST /v1/a2a/connect.
                   Proves the user consented to the scopes we asked for.
    request token  us -> Muse, the Bearer token on every A2A call.
                   Proves the call comes from this agent under a specific grant.
    receipt        Muse -> us, returned alongside the data (``pact.receipt``).
                   Signed record of what was disclosed; kept in the audit log.

Claim names follow the published PACT spec (https://openpactprotocol.org/spec)
where it defines them: space-separated ``scope``, ``grant_id``, and the
receipt claims ``grantId``, ``user``, ``pa``, ``brand``, ``scopesUsed``,
``actions``, and ``ts``. Published PACT has the personal agent calling the
business; this POC runs the other direction, so the receipt also carries two
SeatAll extensions, ``transactionId`` and ``resultHash``, that bind it to one
request and one result.

Keys
----
Muse-signed tokens (grants and receipts) are verified through a ``KeyResolver``.
``StaticKeyResolver`` uses the local HS256 dev secret. ``JwksKeyResolver``
fetches public keys from a JWKS URL and accepts only ES256/RS256, as PACT
requires. Setting ``PACT_JWKS_URL`` switches to JWKS with no other code changes.
"""

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Protocol

import jwt

from app.config import REQUIRED_SCOPES, Settings
from app.errors import A2AError
from app.schemas import MuseConnection


MOCK_ALGORITHM = "HS256"
PACT_ALGORITHMS = ("ES256", "RS256")  # PACT §3.2: reject every other algorithm
REQUEST_TOKEN_LIFETIME_SECONDS = 120  # what the PACT reference signer uses
MAX_REQUEST_TOKEN_LIFETIME_SECONDS = 300  # PACT §3.2 ceiling
GRANT_REQUIRED_CLAIMS = ["iss", "sub", "aud", "exp", "iat", "scope", "grant_id"]


# --- key resolution ---------------------------------------------------------------


class KeyResolver(Protocol):
    algorithms: tuple[str, ...]

    def key_for(self, token: str) -> Any: ...


class StaticKeyResolver:
    """Mock: one shared HS256 secret for every Muse-signed token."""

    def __init__(self, secret: str):
        self.algorithms = (MOCK_ALGORITHM,)
        self._secret = secret

    def key_for(self, token: str) -> str:
        return self._secret


class JwksKeyResolver:
    """Production: the public key named by the token's ``kid``, from a JWKS URL."""

    def __init__(self, jwks_url: str):
        self.algorithms = PACT_ALGORITHMS
        self._client = jwt.PyJWKClient(jwks_url, cache_keys=True)

    def key_for(self, token: str) -> Any:
        return self._client.get_signing_key_from_jwt(token).key


def muse_key_resolver(settings: Settings) -> KeyResolver:
    if settings.pact_jwks_url:
        return _jwks_resolver(settings.pact_jwks_url)
    return StaticKeyResolver(settings.mock_pact_signing_key)


@lru_cache(maxsize=4)
def _jwks_resolver(jwks_url: str) -> JwksKeyResolver:
    # Cached so the fetched key set is reused across requests.
    return JwksKeyResolver(jwks_url)


# --- grant tokens (Step 2) ----------------------------------------------------------


@dataclass(frozen=True)
class VerifiedGrant:
    grant_id: str
    issuer: str
    subject: str
    scopes: tuple[str, ...]
    issued_at: datetime
    expires_at: datetime


def verify_grant_token(token: str, *, settings: Settings, muse_agent_id: str) -> VerifiedGrant:
    """Verify the PACT grant a Muse agent presents when connecting.

    Checks the signature, issuer, audience, and expiry; that the grant was
    issued to the Muse agent that is connecting (``sub``); and that every scope
    this agent requires was granted.
    """
    resolver = muse_key_resolver(settings)
    try:
        claims = jwt.decode(
            token,
            resolver.key_for(token),
            algorithms=list(resolver.algorithms),
            audience=settings.agent_id,
            issuer=settings.muse_issuer,
            leeway=settings.clock_skew_seconds,
            options={"require": GRANT_REQUIRED_CLAIMS},
        )
    except jwt.ExpiredSignatureError as exc:
        raise A2AError(401, "grant_expired", "The PACT grant token has expired.") from exc
    except jwt.InvalidIssuerError as exc:
        raise A2AError(401, "untrusted_issuer", f"PACT grants must be issued by {settings.muse_issuer}.") from exc
    except jwt.InvalidAudienceError as exc:
        raise A2AError(401, "invalid_audience", f"The PACT grant was not issued for {settings.agent_id}.") from exc
    except jwt.PyJWKClientConnectionError as exc:
        raise A2AError(503, "jwks_unavailable", "Could not fetch the issuer's signing keys.") from exc
    except jwt.PyJWTError as exc:
        raise A2AError(401, "invalid_grant", f"The PACT grant token is invalid: {exc}") from exc

    if claims["sub"] != muse_agent_id:
        raise A2AError(403, "grant_subject_mismatch", "The PACT grant was issued to a different Muse agent.")
    scopes = tuple(str(claims["scope"]).split())
    missing = [scope for scope in REQUIRED_SCOPES if scope not in scopes]
    if missing:
        raise A2AError(403, "insufficient_scope", f"The PACT grant is missing required scopes: {', '.join(missing)}.")

    return VerifiedGrant(
        grant_id=claims["grant_id"],
        issuer=claims["iss"],
        subject=claims["sub"],
        scopes=scopes,
        issued_at=datetime.fromtimestamp(claims["iat"], timezone.utc),
        expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc),
    )


# --- request tokens (Step 3, outbound) --------------------------------------------


def mint_request_token(
    *,
    settings: Settings,
    connection: MuseConnection,
    transaction_id: str,
    scopes: tuple[str, ...] = REQUIRED_SCOPES,
) -> str:
    """Sign the Bearer token for one A2A call to Muse.

    Shaped like a PACT personal-agent JWT (§3.2): short-lived, a single
    audience, and ``jti`` set to the transaction id so Muse can tie the token to
    exactly one message. Mock HS256; production would use ES256/RS256 with our
    public keys published as a JWKS.
    """
    now = int(time.time())
    claims = {
        "iss": settings.agent_id,
        "sub": connection.muse_agent_id,
        "aud": settings.muse_issuer,
        "iat": now,
        "exp": now + REQUEST_TOKEN_LIFETIME_SECONDS,
        "jti": transaction_id,
        "grant_id": connection.grant_id,
        "scope": " ".join(scopes),
    }
    return jwt.encode(claims, settings.agent_signing_key, algorithm=MOCK_ALGORITHM)


# --- receipts (Step 3, inbound) -----------------------------------------------------


def result_hash(result: Any) -> str:
    """SHA-256 of the result as sorted-key, whitespace-free JSON.

    Both sides must canonicalize the same way; a production spec would pin
    this down (for example with RFC 8785 JCS).
    """
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_receipt(
    jws: str,
    claims: Mapping[str, Any],
    *,
    settings: Settings,
    connection: MuseConnection,
    transaction_id: str,
    events: list[Any],
) -> dict[str, Any]:
    """Verify a PACT receipt and check that it covers exactly this exchange.

    Returns the signed claims for the audit log. Raises ``invalid_receipt`` if
    the signature fails, the readable ``claims`` differ from the signed ones,
    or the receipt names a different grant, user, agent, transaction, or result.
    """
    resolver = muse_key_resolver(settings)
    try:
        signed = jwt.decode(jws, resolver.key_for(jws), algorithms=list(resolver.algorithms))
    except jwt.PyJWTError as exc:
        raise A2AError(502, "invalid_receipt", f"Receipt signature check failed: {exc}") from exc

    if dict(claims) != signed:
        raise A2AError(502, "invalid_receipt", "Receipt claims differ from its signed payload.")
    expected = {
        "grantId": connection.grant_id,
        "user": connection.muse_agent_id,
        "pa": settings.muse_issuer,
        "brand": settings.agent_id,
        "transactionId": transaction_id,
        "resultHash": result_hash(events),
    }
    mismatched = sorted(key for key, value in expected.items() if signed.get(key) != value)
    if mismatched:
        raise A2AError(502, "invalid_receipt", f"Receipt does not match this exchange: {', '.join(mismatched)}.")
    if not set(signed.get("scopesUsed") or []) <= set(connection.scopes):
        raise A2AError(502, "invalid_receipt", "Receipt records scopes outside the grant.")
    return signed
