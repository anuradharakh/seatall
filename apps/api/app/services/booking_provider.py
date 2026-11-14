"""HTTP client for the demo booking provider (apps/fake_booking, port 8090).

One module is the swap point for a real provider later. Every call raises
ProviderUnavailable (network) or ProviderError (the provider said no); callers
turn those into a message the agent can act on.
"""

import os
import threading

import requests

TIMEOUT = float(os.getenv("BOOKING_PROVIDER_TIMEOUT", "10"))
_token_lock = threading.Lock()
_credentials = {}   # audience -> Google ID-token credentials (refreshed before they expire)


class ProviderUnavailable(Exception):
    """The provider did not answer."""


class ProviderError(Exception):
    """The provider answered with an error (`code` is its machine-readable reason)."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.status, self.code, self.message = status, code, message


def _base() -> str:
    return os.getenv("BOOKING_PROVIDER_URL", "http://localhost:8090").rstrip("/")


def _id_token() -> str | None:
    """A Google ID token for the provider, when BOOKING_PROVIDER_AUTH=google (Cloud Run: the provider is private, so
    its address only answers callers who show a token for it). Off by default: local runs send no token. The token
    comes from Cloud Run's metadata server (no key file) and is reused until it is about to expire."""
    if os.getenv("BOOKING_PROVIDER_AUTH", "").lower() != "google":
        return None
    audience = _base()
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token
        with _token_lock:
            creds = _credentials.get(audience)
            if creds is None:
                creds = _credentials[audience] = id_token.fetch_id_token_credentials(audience)
            if not creds.valid:
                creds.refresh(Request())
            return creds.token
    except Exception as exc:     # no metadata server (not on Cloud Run), or no permission to mint a token
        _credentials.pop(audience, None)
        raise ProviderUnavailable(f"could not get a Google ID token for the booking service: {exc}") from exc


def _call(method: str, path: str, headers: dict | None = None, **kwargs) -> dict:
    key = os.getenv("BOOKING_PROVIDER_KEY")   # the provider's service credential (required when it is deployed)
    if key:
        headers = {**(headers or {}), "X-Service-Key": key}
    token = _id_token()
    if token:
        headers = {**(headers or {}), "Authorization": f"Bearer {token}"}
    try:
        resp = requests.request(method, _base() + path, headers=headers, timeout=TIMEOUT, **kwargs)
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise ProviderUnavailable(str(exc)) from exc
    if resp.status_code >= 400:
        try:
            err = resp.json().get("error") or {}
        except ValueError:
            err = {}
        if not err and resp.status_code == 422:
            err = {"code": "invalid_request", "message": "The provider rejected the request."}
        raise ProviderError(resp.status_code, err.get("code", "provider_error"), err.get("message", resp.text[:200]))
    return resp.json()


def register_venue(place: dict) -> dict:
    """Register a Google Places result (idempotent); returns the provider venue. Whether it serves brunch and lunch
    picks the demo venue's service times the first time it is registered."""
    return _call("POST", "/v1/demo/venues", json={
        "place_id": place["place_id"], "name": place["name"], "address": place.get("address") or place["name"],
        "price_level": place.get("price_level"),
        "serves_brunch": place.get("serves_brunch"), "serves_lunch": place.get("serves_lunch"),
    })


def availability(venue_id: str, date: str, party_size: int) -> dict:
    return _call("GET", "/v1/availability", params={"venue_id": venue_id, "date": date, "party_size": party_size})


def create_hold(slot_id: str, user_id: str, party_size: int, key: str) -> dict:
    return _call("POST", "/v1/holds", headers={"Idempotency-Key": key},
                 json={"slot_id": slot_id, "user_id": user_id, "party_size": party_size})


def release_hold(hold_id: str) -> dict:
    return _call("DELETE", f"/v1/holds/{hold_id}")


def confirm_reservation(hold_token: str, user_id: str, guest: dict, key: str,
                        accept_cancellation_policy: bool = False, special_requests: str | None = None) -> dict:
    return _call("POST", "/v1/reservations", headers={"Idempotency-Key": key}, json={
        "hold_token": hold_token, "user_id": user_id, "guest": guest,
        "accept_cancellation_policy": accept_cancellation_policy, "special_requests": special_requests,
    })


def get_reservation(reservation_id: str) -> dict:
    return _call("GET", f"/v1/reservations/{reservation_id}")


def cancel_reservation(reservation_id: str) -> dict:
    return _call("POST", f"/v1/reservations/{reservation_id}/cancel")


def get_events(reservation_id: str) -> list[dict]:
    """The reservation's history (what happened and who did it)."""
    return _call("GET", f"/v1/reservations/{reservation_id}/events")


def venue_cancel(reservation_id: str, reason: str | None = None) -> dict:
    """Demo only: make the venue cancel the reservation (the provider must have its demo tools on)."""
    return _call("POST", f"/v1/demo/reservations/{reservation_id}/venue-cancel", json={"reason": reason})
