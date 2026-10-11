"""Verify the personal-agent JWT on every inbound A2A call (PACT §3.2)."""

import time
from dataclasses import dataclass

import jwt

from app.config import RegisteredAgent, Settings
from app.errors import not_linked, unauthenticated
from app.keys import JwksKeyResolver


ALLOWED_ALGORITHMS = ("ES256", "RS256")  # §3.2: providers MUST reject others
MAX_LIFETIME_SECONDS = 300  # §3.2: exp at most 300 s after iat
MAX_CLOCK_SKEW_SECONDS = 30  # §3.2: at most 30 s


@dataclass(frozen=True)
class VerifiedCaller:
    issuer: str
    sub: str
    user_id: str
    jti: str | None


def verify_personal_agent_jwt(
    authorization: str | None,
    *,
    settings: Settings,
    agents: dict[str, RegisteredAgent],
    resolvers: dict[str, JwksKeyResolver],
) -> VerifiedCaller:
    """Authenticate the calling personal agent and map its user to a SeatAll user.

    Raises 401 for any token problem, and 403 when the token is valid but the
    (issuer, sub) pair is not linked to one of the four test users.
    """
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated("Missing Bearer personal-agent JWT.")

    try:
        header = jwt.get_unverified_header(token)
        unverified_issuer = jwt.decode(token, options={"verify_signature": False}).get("iss")
    except jwt.PyJWTError as exc:
        raise unauthenticated(f"Malformed JWT: {exc}") from exc
    if header.get("alg") not in ALLOWED_ALGORITHMS:
        raise unauthenticated(f"JWT alg must be one of {', '.join(ALLOWED_ALGORITHMS)}.")
    agent = agents.get(unverified_issuer)
    if agent is None or not agent.enabled:
        raise unauthenticated("Unknown or disabled personal agent.")

    try:
        claims = jwt.decode(
            token,
            resolvers[agent.issuer].key_for(token),
            algorithms=list(ALLOWED_ALGORITHMS),
            audience=agent.audience,
            issuer=agent.issuer,
            leeway=MAX_CLOCK_SKEW_SECONDS,
            options={"require": ["iss", "sub", "aud", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise unauthenticated("Personal-agent JWT has expired.") from exc
    except jwt.InvalidAudienceError as exc:
        raise unauthenticated("Personal-agent JWT audience is not this provider.") from exc
    except jwt.PyJWTError as exc:
        raise unauthenticated(f"Personal-agent JWT rejected: {exc}") from exc

    if not isinstance(claims["aud"], str):
        raise unauthenticated("aud must be a single string.")
    if claims["exp"] - claims["iat"] > MAX_LIFETIME_SECONDS:
        raise unauthenticated("JWT lifetime exceeds 300 s.")
    if claims["iat"] > time.time() + MAX_CLOCK_SKEW_SECONDS:
        raise unauthenticated("JWT iat is more than 30 s in the future.")
    sub = claims["sub"]
    if not isinstance(sub, str) or not sub.strip():
        raise unauthenticated("sub must be a non-empty string.")

    user_id = settings.account_links.get((agent.issuer, sub))
    if user_id is None:
        raise not_linked("This personal-agent user is not linked to a SeatAll account.")
    return VerifiedCaller(issuer=agent.issuer, sub=sub, user_id=user_id, jti=claims.get("jti"))
