"""S16a gate: Google Calendar connections live in Postgres, encrypted; an expired one degrades cleanly.

Google is faked; storage, encryption, status and availability are real.
Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import CalendarConnection
from app.db.session import session_scope
from app.persistence import availability, calendar
from app.persistence.calendar import CalendarError
from app.security import crypto
from app.services import availability_service, google_calendar
from app.services.google_calendar import TokenRevoked
from scripts.seed import sid

ANU, BESTE = str(sid("user", "anu")), str(sid("user", "beste"))
REFRESH = "1//super-secret-refresh-token"
TOKEN = {"refresh_token": REFRESH, "access_token": "short-lived", "email": "anu.test@gmail.com"}


class FakeGoogle:
    """Records what the app asks Google and answers from a script."""

    def __init__(self):
        self.refreshed, self.free_busy_calls, self.revoked = [], [], []
        self.revoked_tokens = False
        self.network_down = False
        self.cals = [{"id": "anu.test@gmail.com", "summary": "Anu", "primary": True}, {"id": "team@group.calendar.google.com", "summary": "Team", "primary": False}]
        self.busy = [{"start": "2026-10-13T15:00:00Z", "end": "2026-10-13T17:00:00Z"}]

    def refresh_access_token(self, refresh_token):
        self.refreshed.append(refresh_token)
        if self.revoked_tokens:
            raise TokenRevoked("invalid_grant")
        return "access-1"

    def free_busy(self, access, tmin, tmax, ids=None):
        if self.network_down:
            raise ConnectionError("offline")
        self.free_busy_calls.append((access, ids))
        return self.busy

    def list_calendars(self, access):
        return self.cals

    def revoke(self, token):
        self.revoked.append(token)


@pytest.fixture(autouse=True)
def isolated_key(monkeypatch):
    monkeypatch.setenv("SEATALL_LOCAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    crypto._local_fernet.cache_clear()
    yield
    crypto._local_fernet.cache_clear()


@pytest.fixture
def google(monkeypatch, seeded):
    fake = FakeGoogle()
    for name in ("refresh_access_token", "free_busy", "list_calendars", "revoke"):
        monkeypatch.setattr(google_calendar, name, getattr(fake, name))
    with session_scope() as s:                                   # a clean slate for each test
        for row in s.scalars(select(CalendarConnection)):
            s.delete(row)
    return fake


def row(user=ANU):
    with session_scope() as s:
        r = s.get(CalendarConnection, uuid.UUID(user))
        return None if r is None else {"ct": bytes(r.encrypted_refresh_token), "ver": r.kms_key_version, "status": r.status,
                                       "selected": list(r.selected_calendar_ids), "synced": r.last_synced_at, "email": r.account_email}


def test_the_refresh_token_is_encrypted_at_rest_and_the_access_token_is_never_kept(google):
    info = calendar.save_connection(ANU, TOKEN)
    assert info["connected"] is True and info["email"] == "anu.test@gmail.com" and info["selected_calendar_ids"] == ["primary"]
    r = row()
    assert REFRESH.encode() not in r["ct"] and b"short-lived" not in r["ct"]                  # unreadable in the database
    assert r["ver"] == "local-v1" and crypto.decrypt(r["ct"], r["ver"]).decode() == REFRESH
    assert REFRESH not in str(info) and "short-lived" not in str(info)                          # and never returned


def test_a_connection_needs_a_refresh_token_an_email_and_a_real_user(google):
    for bad in ({"email": "x@gmail.com"}, {"refresh_token": "r"}, {}):
        with pytest.raises(CalendarError) as exc:
            calendar.save_connection(ANU, bad)
        assert exc.value.kind == "invalid"
    with pytest.raises(CalendarError):
        calendar.save_connection(str(uuid.uuid4()), TOKEN)
    assert row() is None


def test_reconnecting_the_same_account_keeps_the_chosen_calendars_a_new_account_resets_them(google):
    calendar.save_connection(ANU, TOKEN)
    calendar.set_selected(ANU, ["team@group.calendar.google.com"])
    calendar.save_connection(ANU, {**TOKEN, "refresh_token": "1//new"})
    assert row()["selected"] == ["team@group.calendar.google.com"]
    calendar.save_connection(ANU, {**TOKEN, "email": "other@gmail.com"})
    assert row()["selected"] == ["primary"]


def test_busy_times_come_from_the_chosen_calendars_with_a_fresh_access_token(google):
    calendar.save_connection(ANU, TOKEN)
    calendar.set_selected(ANU, ["anu.test@gmail.com", "team@group.calendar.google.com"])
    google.refreshed.clear()                                                                    # (choosing calendars also minted one)
    busy = calendar.busy(ANU, "2026-10-13T00:00:00Z", "2026-10-20T00:00:00Z")
    assert busy == [(datetime(2026, 10, 13, 15, tzinfo=timezone.utc), datetime(2026, 10, 13, 17, tzinfo=timezone.utc))]
    assert google.refreshed == [REFRESH] and google.free_busy_calls == [("access-1", ["anu.test@gmail.com", "team@group.calendar.google.com"])]
    assert row()["synced"] is not None
    assert calendar.busy(BESTE, "a", "b") is None                                               # nobody connected


def test_when_google_rejects_the_token_the_connection_expires_and_planning_carries_on(google):
    calendar.save_connection(ANU, TOKEN)
    google.revoked_tokens = True
    assert calendar.busy(ANU, "a", "b") is None
    assert row()["status"] == "expired"
    st = calendar.status(ANU)
    assert (st["connected"], st["status"], st["needs_reconnect"]) == (False, "expired", True)

    google.refreshed.clear()
    assert calendar.busy(ANU, "a", "b") is None and google.refreshed == []                      # no more calls to Google until reconnected
    google.revoked_tokens = False
    calendar.save_connection(ANU, TOKEN)                                                        # reconnect
    assert calendar.status(ANU)["connected"] is True and calendar.busy(ANU, "a", "b")


def test_a_network_blip_or_a_bad_key_does_not_expire_the_connection(google, monkeypatch):
    calendar.save_connection(ANU, TOKEN)
    google.network_down = True
    assert calendar.busy(ANU, "a", "b") is None and row()["status"] == "active"
    google.network_down = False
    monkeypatch.setenv("SEATALL_LOCAL_ENCRYPTION_KEY", Fernet.generate_key().decode())         # as if the key were lost
    crypto._local_fernet.cache_clear()
    assert calendar.busy(ANU, "a", "b") is None and row()["status"] == "active"


def test_choosing_calendars_is_validated_against_the_account(google):
    calendar.save_connection(ANU, TOKEN)
    listed = calendar.calendars(ANU)
    assert [(c["id"], c["selected"]) for c in listed] == [("anu.test@gmail.com", True), ("team@group.calendar.google.com", False)]   # 'primary' = the primary one
    assert calendar.set_selected(ANU, ["team@group.calendar.google.com", "team@group.calendar.google.com"]) == ["team@group.calendar.google.com"]
    for bad in ([], ["not-mine@gmail.com"], [f"c{i}" for i in range(21)]):
        with pytest.raises(CalendarError) as exc:
            calendar.set_selected(ANU, bad)
        assert exc.value.kind == "invalid"
    google.revoked_tokens = True
    with pytest.raises(CalendarError) as exc:
        calendar.calendars(ANU)
    assert exc.value.kind == "expired" and row()["status"] == "expired"


def test_disconnecting_revokes_at_google_and_deletes_the_row(google):
    calendar.save_connection(ANU, TOKEN)
    calendar.disconnect(ANU)
    assert google.revoked == [REFRESH] and row() is None
    calendar.disconnect(ANU)                                                                    # again: nothing happens
    assert calendar.status(ANU)["status"] == "none"


def test_the_endpoints(google, monkeypatch):
    from main import app
    client = TestClient(app)
    assert client.get(f"/users/{ANU}/calendar/status").json()["status"] == "none"

    monkeypatch.setattr(google_calendar, "exchange_code", lambda code: TOKEN)
    from app.security import oauth_state
    ok = client.get("/calendar/google/callback", params={"code": "abc", "state": oauth_state.issue(ANU)})
    assert "Connected anu.test@gmail.com" in ok.text and calendar.status(ANU)["connected"]
    monkeypatch.setattr(google_calendar, "exchange_code", lambda code: {"email": "x@gmail.com"})   # no refresh token
    assert "Couldn't connect" in client.get("/calendar/google/callback", params={"code": "abc", "state": oauth_state.issue(BESTE)}).text
    assert "cancelled" in client.get("/calendar/google/callback", params={"error": "access_denied"}).text

    assert [c["id"] for c in client.get("/api/me/calendars", params={"user_id": ANU}).json()["calendars"]][0] == "anu.test@gmail.com"
    assert client.put("/api/me/calendars", params={"user_id": ANU}, json={"calendar_ids": ["nope"]}).status_code == 422
    assert client.put("/api/me/calendars", params={"user_id": ANU}, json={"calendar_ids": ["team@group.calendar.google.com"]}).json() == {"selected_calendar_ids": ["team@group.calendar.google.com"]}
    assert client.get("/api/me/calendars", params={"user_id": BESTE}).status_code == 404       # not connected

    google.revoked_tokens = True
    calendar.busy(ANU, "a", "b")
    assert client.get(f"/users/{ANU}/calendar/status").json()["needs_reconnect"] is True
    assert client.get("/api/me/calendars", params={"user_id": ANU}).status_code == 409
    assert client.post(f"/users/{ANU}/calendar/disconnect").json() == {"connected": False} and row() is None


def test_availability_uses_the_connection_and_degrades_when_it_expires(google):
    calendar.save_connection(ANU, TOKEN)
    now = datetime(2026, 10, 12, 8, 0, tzinfo=timezone.utc)
    r = availability.for_plan("no-plan", [ANU], "America/Chicago", now=now)
    assert r["sources"]["calendar"] == ["Anu"]
    legacy = availability_service.get_availability([ANU])
    assert legacy["connected"] == ["Anu"] and legacy["members"][0]["email"] == "anu.test@gmail.com"

    google.revoked_tokens = True
    r = availability.for_plan("no-plan", [ANU], "America/Chicago", now=now)
    assert r["sources"]["calendar"] == [] and "Anu" in sum(r["sources"].values(), [])         # still covered by another source
    assert availability_service.get_availability([ANU])["members"][0]["needs_reconnect"] is True
