"""The simulated Muse side: its signing key, its personal-agent JWTs, and sample messages.

The mock key lives in data/keys/mock_muse_es256.pem. Its public JWKS is
written next to it, and that file is the "jwks_uri" our registration points
at, so verification goes through the same JWKS code a real agent would.
"""

import json
import time
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

from app.config import MOCK_MUSE_ISSUER, Settings
from app.keys import key_id, load_or_create_es256_key, public_jwks


PA_TOKEN_LIFETIME_SECONDS = 120  # what the PACT reference signer uses


def mock_muse_key(settings: Settings) -> ec.EllipticCurvePrivateKey:
    """Load or create the mock Muse key, and publish its JWKS file."""
    key = load_or_create_es256_key(settings.keys_dir / "mock_muse_es256.pem")
    path = settings.mock_muse_jwks_path
    jwks = json.dumps(public_jwks(key), indent=2)
    if not path.exists() or path.read_text(encoding="utf-8") != jwks:
        path.write_text(jwks, encoding="utf-8")
    return key


def sub_for(settings: Settings, user_id: str) -> str:
    for (issuer, sub), linked_user in settings.account_links.items():
        if issuer == MOCK_MUSE_ISSUER and linked_user == user_id:
            return sub
    raise KeyError(f"No mock Muse account is linked to {user_id}.")


def sign_pa_jwt(
    settings: Settings,
    sub: str,
    *,
    key: ec.EllipticCurvePrivateKey | None = None,
    audience: str | None = None,
    issued_at: int | None = None,
    lifetime: int = PA_TOKEN_LIFETIME_SECONDS,
    kid: str | None = None,
) -> str:
    """A PACT §3.2 personal-agent JWT, signed ES256 by the mock Muse key."""
    key = key or mock_muse_key(settings)
    iat = int(time.time()) if issued_at is None else issued_at
    claims = {
        "iss": MOCK_MUSE_ISSUER,
        "sub": sub,
        "aud": audience or settings.interface_url,
        "iat": iat,
        "exp": iat + lifetime,
        "jti": uuid4().hex,
    }
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": kid or key_id(key)})


def send_request(text: str | None = None, *, parts: list[dict[str, Any]] | None = None,
                 message_id: str | None = None) -> dict[str, Any]:
    return {
        "message": {
            "messageId": message_id or f"m-{uuid4()}",
            "role": "ROLE_USER",
            "parts": parts if parts is not None else [{"text": text}],
        }
    }


def _when(day: date, clock: str) -> str:
    return f"{day:%a %b} {day.day}, {clock}"


def tidy_message(name: str, today: date) -> str:
    """A well-formatted message, like a careful agent would write."""
    d = [today + timedelta(days=n) for n in (5, 9, 3, 12)]
    return (
        f"Here are events {name} saved on Instagram:\n"
        f"1. AI Builders Night: Shipping LLM Agents at West Loop Innovation Hub, Chicago - "
        f"{_when(d[0], '6:30 PM')} https://www.instagram.com/p/MOCKa1b2c3/\n"
        f"2. Open Source Saturday Hack Session at Hyde Park Tech Commons - {_when(d[1], '11:00 AM')} "
        f"https://www.threads.net/@hpcodeclub/post/MOCKd4e5f6\n"
        f"3. Late Set: Chicago House Revival at Pilsen Sound Lab - {_when(d[2], '10 PM')}\n"
        f"4. Indie Showcase: Four Local Bands at Lakeview Music Room - {_when(d[3], '8 PM')} "
        f"https://www.instagram.com/p/MOCKg7h8i9/"
    )


def messy_message(name: str, today: date) -> str:
    """Run-on, lowercase, vague times, a link on its own line: closer to real chat."""
    hackathon = today + timedelta(days=15)
    return (
        f"ok so {name.lower()} has been looking at a bunch of stuff lol. that ai meetup thing at "
        f"1871 thurs 6:30pm?? looked fun\n"
        f"https://instagr.am/p/XyZ123\n"
        f"also jazz night @ Green Mill fri 9ish (saw it on threads) ; and the big hackathon "
        f"{hackathon:%b} {hackathon.day} no idea where tbh. oh and some DJ set at Smartbar sat 11pm "
        f"https://www.threads.net/@smartbarchicago/post/C9mock"
    )


SAMPLE_MESSAGES = {"tidy": tidy_message, "messy": messy_message}
