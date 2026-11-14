"""Sign-in: check an email and password, keep a cookie session (table user_sessions), and say who a request is from.

The cookie holds a random token; the table holds only its SHA-256 (the column is called refresh_token_hash), so a copy of the database cannot be used to sign in.
"""

import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import User, UserSession
from app.db.session import session_scope
from app.security.passwords import DUMMY_HASH, hash_password, needs_rehash, verify_password

COOKIE_NAME = "seatall_session"
SESSION_DAYS = 14
MAX_FAILURES = 5                      # wrong passwords in a row before the account is locked for a while
LOCK_MINUTES = 15


def is_prod() -> bool:
    return os.getenv("SEATALL_ENV", "local").lower() in ("prod", "production")


@dataclass
class LoginResult:
    ok: bool
    reason: str | None = None                 # "wrong" | "locked"
    token: str | None = None
    user: dict | None = None
    retry_minutes: int | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def public_user(u: User) -> dict:
    return {"id": str(u.id), "handle": u.handle, "display_name": u.display_name, "full_name": u.full_name}


def login(email: str, password: str, user_agent: str | None = None) -> LoginResult:
    """A wrong email and a wrong password look the same to the caller. Five wrong passwords in a row lock the account for 15 minutes."""
    now = _now()
    with session_scope() as s:
        user = s.scalar(select(User).where(User.email == (email or "").strip(), User.deleted_at.is_(None)))
        if user is None or user.status == "deleted" or not user.password_hash:
            verify_password(password, DUMMY_HASH)           # same work as a real check
            return LoginResult(False, "wrong")
        if user.locked_until and user.locked_until > now:
            return LoginResult(False, "locked", retry_minutes=max(1, int((user.locked_until - now).total_seconds() // 60) + 1))
        if not verify_password(password, user.password_hash):
            user.failed_login_count += 1
            if user.failed_login_count >= MAX_FAILURES:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_login_count = 0
            return LoginResult(False, "wrong")
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.failed_login_count, user.locked_until, user.last_login_at = 0, None, now
        token = secrets.token_urlsafe(32)
        s.add(UserSession(user_id=user.id, refresh_token_hash=_digest(token), user_agent=(user_agent or "")[:300] or None,
                          expires_at=now + timedelta(days=SESSION_DAYS)))
        return LoginResult(True, token=token, user=public_user(user))


def user_for_token(token: str | None) -> dict | None:
    """The signed-in person for a cookie token, or None (unknown, expired, signed out, or the account is no longer active)."""
    if not token:
        return None
    now = _now()
    with session_scope() as s:
        row = s.scalar(select(UserSession).where(UserSession.refresh_token_hash == _digest(token)))
        if row is None or row.revoked_at is not None or row.expires_at <= now:
            return None
        user = s.get(User, row.user_id)
        if user is None or user.status != "active" or user.deleted_at is not None:
            return None
        return public_user(user)


def logout(token: str | None) -> None:
    if not token:
        return
    with session_scope() as s:
        row = s.scalar(select(UserSession).where(UserSession.refresh_token_hash == _digest(token)))
        if row is not None and row.revoked_at is None:
            row.revoked_at = _now()


def set_password(handle: str, password: str) -> bool:
    """Store a new password for a person (used by the seed and by a one-off account script). Returns False when nobody has that handle."""
    with session_scope() as s:
        user = s.scalar(select(User).where(User.handle == handle))
        if user is None:
            return False
        user.password_hash = hash_password(password)
        user.failed_login_count, user.locked_until = 0, None
        return True

