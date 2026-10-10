# app/services/google_calendar.py
# Thin Google Calendar OAuth + free/busy client over plain HTTP (uses `requests`).
# It keeps nothing: the encrypted refresh token lives in Postgres (app/persistence/calendar.py);
# every call here takes the token it needs and returns data.

import os
from urllib.parse import urlencode

import requests

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
FREEBUSY_URI = "https://www.googleapis.com/calendar/v3/freeBusy"
CALENDAR_LIST_URI = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
USERINFO_URI = "https://www.googleapis.com/oauth2/v2/userinfo"

SCOPES = "openid email https://www.googleapis.com/auth/calendar.readonly"


def _config():
    return (
        os.getenv("GOOGLE_OAUTH_CLIENT_ID"),
        os.getenv("GOOGLE_OAUTH_CLIENT_SECRET"),
        os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "http://localhost:8080/calendar/google/callback"),
    )


def is_configured() -> bool:
    cid, secret, _ = _config()
    return bool(cid and secret)


def build_auth_url(state: str, login_hint: str = None) -> str:
    cid, _, redirect = _config()
    params = {
        "client_id": cid,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",       # get a refresh token
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
    }
    if login_hint:
        params["login_hint"] = login_hint  # pre-select the user's account
    return f"{AUTH_URI}?{urlencode(params)}"


def exchange_code(code: str) -> dict:
    """Exchange an auth code for tokens and attach the account email."""
    cid, secret, redirect = _config()
    resp = requests.post(
        TOKEN_URI,
        data={
            "code": code,
            "client_id": cid,
            "client_secret": secret,
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    resp.raise_for_status()
    tok = resp.json()

    try:
        email = requests.get(
            USERINFO_URI,
            headers={"Authorization": f"Bearer {tok['access_token']}"},
            timeout=15,
        ).json().get("email")
    except Exception:
        email = None
    tok["email"] = email
    return tok


class TokenRevoked(Exception):
    """Google no longer accepts this refresh token (the user revoked access or it expired)."""


def refresh_access_token(refresh_token: str) -> str:
    """Trade the long-lived refresh token for a short-lived access token (never stored)."""
    cid, secret, _ = _config()
    resp = requests.post(
        TOKEN_URI,
        data={"refresh_token": refresh_token, "client_id": cid, "client_secret": secret, "grant_type": "refresh_token"},
        timeout=20,
    )
    if resp.status_code in (400, 401):
        raise TokenRevoked(resp.json().get("error", "invalid_grant") if resp.headers.get("content-type", "").startswith("application/json") else "invalid_grant")
    resp.raise_for_status()
    return resp.json()["access_token"]


def free_busy(access_token: str, time_min_iso: str, time_max_iso: str, calendar_ids: list[str] | None = None) -> list:
    """Busy intervals across the chosen calendars (default: the primary one): [{"start","end"}] (RFC3339).

    Only start and end come back: Google's free/busy never includes event titles or details.
    """
    ids = calendar_ids or ["primary"]
    resp = requests.post(
        FREEBUSY_URI,
        headers={"Authorization": f"Bearer {access_token}"},
        json={"timeMin": time_min_iso, "timeMax": time_max_iso, "items": [{"id": c} for c in ids]},
        timeout=20,
    )
    resp.raise_for_status()
    busy = []
    for cal in resp.json().get("calendars", {}).values():
        if cal.get("errors"):
            continue                       # a calendar that vanished or isn't readable: skip it, don't fail
        busy.extend(cal.get("busy", []))
    return busy


def list_calendars(access_token: str) -> list[dict]:
    """The user's calendars, for choosing which ones count: [{"id","summary","primary"}]."""
    resp = requests.get(CALENDAR_LIST_URI, headers={"Authorization": f"Bearer {access_token}"}, params={"minAccessRole": "freeBusyReader"}, timeout=20)
    resp.raise_for_status()
    return [{"id": c["id"], "summary": c.get("summaryOverride") or c.get("summary") or c["id"], "primary": bool(c.get("primary"))}
            for c in resp.json().get("items", [])]


def revoke(token: str) -> None:
    """Tell Google to forget this token (best effort: disconnecting must work even offline)."""
    try:
        requests.post(REVOKE_URI, data={"token": token}, timeout=10)
    except Exception:
        pass
