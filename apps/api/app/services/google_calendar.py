# app/services/google_calendar.py
# Thin Google Calendar OAuth + free/busy client over plain HTTP (uses `requests`,
# already a dependency). Tokens are stored per user in state.memory.CALENDAR_TOKENS.

import os
import time
from urllib.parse import urlencode

import requests

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
FREEBUSY_URI = "https://www.googleapis.com/calendar/v3/freeBusy"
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
    tok["acquired_at"] = time.time()
    tok["provider"] = "google"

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


def _ensure_fresh(tok: dict) -> dict:
    """Refresh the access token if it's expired and a refresh token exists."""
    expires_in = tok.get("expires_in", 3600)
    if time.time() < tok.get("acquired_at", 0) + expires_in - 60:
        return tok

    refresh = tok.get("refresh_token")
    if not refresh:
        return tok

    cid, secret, _ = _config()
    resp = requests.post(
        TOKEN_URI,
        data={
            "refresh_token": refresh,
            "client_id": cid,
            "client_secret": secret,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if resp.ok:
        new = resp.json()
        tok["access_token"] = new.get("access_token", tok["access_token"])
        tok["expires_in"] = new.get("expires_in", 3600)
        tok["acquired_at"] = time.time()
    return tok


def free_busy(tok: dict, time_min_iso: str, time_max_iso: str) -> list:
    """Return the primary calendar's busy intervals: [{"start","end"}] (RFC3339)."""
    tok = _ensure_fresh(tok)
    resp = requests.post(
        FREEBUSY_URI,
        headers={"Authorization": f"Bearer {tok['access_token']}"},
        json={
            "timeMin": time_min_iso,
            "timeMax": time_max_iso,
            "items": [{"id": "primary"}],
        },
        timeout=20,
    )
    resp.raise_for_status()
    primary = resp.json().get("calendars", {}).get("primary", {})
    return primary.get("busy", [])
