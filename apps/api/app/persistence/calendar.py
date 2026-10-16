"""Google Calendar connections in Postgres (`calendar_connections`), refresh token encrypted (S16a).

Only the long-lived refresh token is stored, encrypted (Cloud KMS in production, a local key in
development, see app/security/crypto.py). Access tokens are minted per call and never kept, and
busy times are fetched live and never stored. If Google stops accepting the token the connection
becomes `expired`, the person is shown a reconnect banner, and availability falls back to the
other sources (entered times, preferred times) instead of failing.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import CalendarConnection, User
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.security import crypto
from app.security.crypto import CryptoError
from app.services import google_calendar
from app.services.google_calendar import TokenRevoked

log = logging.getLogger(__name__)
MAX_SELECTED = 20


class CalendarError(Exception):
    """`kind` is one of: not_found, invalid, expired."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def save_connection(user_id: str, token: dict) -> dict:
    """Store (or replace) the person's connection from a Google token response."""
    uid = _uuid(user_id)
    refresh, email = token.get("refresh_token"), token.get("email")
    if uid is None:
        raise CalendarError("invalid", "Unknown user")
    if not refresh or not email:
        raise CalendarError("invalid", "Google did not return everything needed (a refresh token and your email). "
                                       "Try connecting again and allow access.")
    ciphertext, version = crypto.encrypt(refresh.encode())
    with session_scope() as s:
        if s.get(User, uid) is None:
            raise CalendarError("invalid", "Unknown user")
        row = s.get(CalendarConnection, uid)
        if row is None:
            row = CalendarConnection(user_id=uid, provider="google")
            s.add(row)
        elif row.account_email != email:
            row.selected_calendar_ids = ["primary"]               # a different Google account: its calendars differ
        row.account_email, row.encrypted_refresh_token, row.kms_key_version, row.status = email, ciphertext, version, "active"
    return status(user_id)


def _refresh_token(row: CalendarConnection) -> str:
    return crypto.decrypt(row.encrypted_refresh_token, row.kms_key_version).decode()


def status(user_id: str) -> dict:
    """What the web app needs to show: connected, or needs a reconnect, and which calendars count."""
    uid = _uuid(user_id)
    with session_scope() as s:
        row = s.get(CalendarConnection, uid) if uid else None
        return {
            "connected": bool(row and row.status == "active"),
            "status": row.status if row else "none",
            "needs_reconnect": bool(row and row.status in ("expired", "revoked")),
            "provider": "google" if row else None,
            "email": row.account_email if row else None,
            "selected_calendar_ids": list(row.selected_calendar_ids) if row else [],
            "last_synced_at": row.last_synced_at.isoformat() if row and row.last_synced_at else None,
            "configured": google_calendar.is_configured(),
        }


def _mark(user_id, new_status: str) -> None:
    with session_scope() as s:
        row = s.get(CalendarConnection, user_id)
        if row is not None:
            row.status = new_status


def _access_token(user_id: str) -> tuple[str, CalendarConnection | None]:
    """A fresh access token for this person, or raises CalendarError (and marks the connection expired)."""
    uid = _uuid(user_id)
    with session_scope() as s:
        row = s.get(CalendarConnection, uid) if uid else None
        if row is None:
            raise CalendarError("not_found", "No calendar is connected")
        if row.status != "active":
            raise CalendarError("expired", "The calendar connection has expired; reconnect it")
        refresh, selected = _refresh_token(row), list(row.selected_calendar_ids)
    try:
        return google_calendar.refresh_access_token(refresh), selected
    except TokenRevoked:
        _mark(uid, "expired")
        raise CalendarError("expired", "Google no longer accepts this connection; reconnect it")


def disconnect(user_id: str) -> None:
    """Forget the connection: revoke the token at Google (best effort) and delete the row."""
    uid = _uuid(user_id)
    with session_scope() as s:
        row = s.get(CalendarConnection, uid) if uid else None
        if row is None:
            return
        try:
            google_calendar.revoke(_refresh_token(row))
        except CryptoError:
            log.warning("could not decrypt a calendar token to revoke it (user=%s); deleting it anyway", user_id)
        s.delete(row)


def calendars(user_id: str) -> list[dict]:
    """The person's calendars with whether each one counts toward availability."""
    access, selected = _access_token(user_id)
    return [{**c, "selected": c["id"] in selected or (c["primary"] and "primary" in selected)}
            for c in google_calendar.list_calendars(access)]


def set_selected(user_id: str, calendar_ids: list[str]) -> list[str]:
    ids = list(dict.fromkeys(i for i in calendar_ids or [] if isinstance(i, str) and 0 < len(i) <= 200))
    if not ids or len(ids) > MAX_SELECTED:
        raise CalendarError("invalid", f"Pick between 1 and {MAX_SELECTED} calendars")
    access, _ = _access_token(user_id)
    known = {c["id"] for c in google_calendar.list_calendars(access)} | {"primary"}
    if set(ids) - known:
        raise CalendarError("invalid", "One of those calendars isn't on your account")
    with session_scope() as s:
        s.get(CalendarConnection, _uuid(user_id)).selected_calendar_ids = ids
    return ids


def _aware(value: str) -> datetime:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def busy(user_id: str, time_min: str, time_max: str):
    """Busy intervals [(start, end)] from the person's chosen calendars, or None if there is no
    working connection (none, expired, undecryptable, or Google unreachable)."""
    try:
        access, selected = _access_token(user_id)
        raw = google_calendar.free_busy(access, time_min, time_max, selected)
    except CalendarError:
        return None
    except CryptoError:
        log.exception("calendar token could not be decrypted (user=%s)", user_id)
        return None
    except Exception:
        log.exception("calendar free/busy failed (user=%s)", user_id)
        return None
    with session_scope() as s:
        row = s.get(CalendarConnection, _uuid(user_id))
        if row is not None:
            row.last_synced_at = datetime.now(timezone.utc)
    return [(_aware(b["start"]), _aware(b["end"])) for b in raw]
