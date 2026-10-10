"""Signed, expiring OAuth `state` (S16b).

The `state` Google hands back to our callback used to be the plain user id, so anyone could call
/calendar/google/callback?state=<someone else's id> with their own Google code and attach their
calendar to another person's profile. It is now a token the server signed:

    v1.<base64url payload {user id, random nonce, expiry}>.<base64url HMAC-SHA256>

The callback takes the user id only from a token whose signature and expiry check out, so a forged,
altered, expired or unsigned value is refused before anything is exchanged or stored.

The signing secret is SEATALL_OAUTH_STATE_SECRET. In development one is created on first use in a
git-ignored, owner-only file; with SEATALL_ENV=prod it must be set (Secret Manager), never generated.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import stat
import time
from functools import lru_cache
from pathlib import Path

TTL_SECONDS = 600
KEY_FILE = Path(__file__).resolve().parents[2] / ".local_oauth_state_secret"


class StateError(Exception):
    """The state is missing, malformed, tampered with, or expired."""


@lru_cache(maxsize=1)
def _secret() -> bytes:
    configured = os.getenv("SEATALL_OAUTH_STATE_SECRET")
    if configured:
        return configured.encode()
    if os.getenv("SEATALL_ENV", "local").lower() in ("prod", "production"):
        raise StateError("Production requires SEATALL_OAUTH_STATE_SECRET")
    if not KEY_FILE.exists():
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IRUSR | stat.S_IWUSR)   # 0600
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(48))
    return KEY_FILE.read_text().strip().encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: str) -> str:
    return _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())


def issue(user_id: str, ttl: int = TTL_SECONDS) -> str:
    """A signed state for this user, valid for `ttl` seconds."""
    payload = _b64(json.dumps({"u": user_id, "n": secrets.token_hex(8), "exp": int(time.time()) + ttl}, separators=(",", ":")).encode())
    return f"v1.{payload}.{_sign(payload)}"


def verify(state: str | None) -> str:
    """The user id inside a valid state; raises StateError otherwise."""
    try:
        version, payload, signature = (state or "").split(".")
    except ValueError:
        raise StateError("This connection link is not valid") from None
    if version != "v1" or not hmac.compare_digest(signature, _sign(payload)):
        raise StateError("This connection link is not valid")
    try:
        data = json.loads(_unb64(payload))
        user_id, expires = str(data["u"]), int(data["exp"])
    except (ValueError, KeyError, TypeError):
        raise StateError("This connection link is not valid") from None
    if time.time() > expires:
        raise StateError("This connection link has expired. Start again from your profile")
    return user_id
