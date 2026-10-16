"""S16b: the Google connect link is signed, so a callback can't be forged to attach a calendar to someone else."""

import base64
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.security import oauth_state
from app.security.oauth_state import StateError

ANU = "71e55092-d781-57de-9591-628e187f72b1"


def test_a_signed_state_gives_back_only_the_user_it_was_issued_for():
    assert oauth_state.verify(oauth_state.issue(ANU)) == ANU
    assert oauth_state.issue(ANU) != oauth_state.issue(ANU)                    # fresh nonce every time


def test_changing_the_user_or_the_signature_is_refused():
    version, payload, signature = oauth_state.issue(ANU).split(".")
    data = json.loads(base64.urlsafe_b64decode(payload + "=="))
    data["u"] = "someone-else"                                                  # an attacker swaps in a victim's id…
    forged_payload = base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
    with pytest.raises(StateError):
        oauth_state.verify(f"{version}.{forged_payload}.{signature}")           # …but cannot re-sign it
    with pytest.raises(StateError):
        oauth_state.verify(f"{version}.{payload}.{signature[:-2]}xx")


def test_the_old_raw_user_id_and_junk_are_refused():
    for bad in (ANU, "", None, "v1.only-two", "v2.a.b", "a.b.c.d", "v1..", "v1.%%%.%%%"):
        with pytest.raises(StateError):
            oauth_state.verify(bad)


def test_a_state_signed_with_another_secret_is_refused(monkeypatch):
    token = oauth_state.issue(ANU)
    monkeypatch.setenv("SEATALL_OAUTH_STATE_SECRET", "a-different-secret")
    oauth_state._secret.cache_clear()
    with pytest.raises(StateError):
        oauth_state.verify(token)


def test_an_expired_state_is_refused(monkeypatch):
    token = oauth_state.issue(ANU, ttl=600)
    now = time.time()
    monkeypatch.setattr(oauth_state.time, "time", lambda: now + 601)
    with pytest.raises(StateError, match="expired"):
        oauth_state.verify(token)


def test_production_never_invents_a_secret(monkeypatch, tmp_path):
    monkeypatch.delenv("SEATALL_OAUTH_STATE_SECRET")
    monkeypatch.setenv("SEATALL_ENV", "prod")
    monkeypatch.setattr(oauth_state, "KEY_FILE", tmp_path / "secret")
    oauth_state._secret.cache_clear()
    with pytest.raises(StateError, match="SEATALL_OAUTH_STATE_SECRET"):
        oauth_state.issue(ANU)
    assert not (tmp_path / "secret").exists()


def test_the_local_secret_file_is_owner_only_and_reused(monkeypatch, tmp_path):
    import stat
    monkeypatch.delenv("SEATALL_OAUTH_STATE_SECRET")
    monkeypatch.setattr(oauth_state, "KEY_FILE", tmp_path / "secret")
    oauth_state._secret.cache_clear()
    token = oauth_state.issue(ANU)
    assert stat.S_IMODE((tmp_path / "secret").stat().st_mode) == 0o600
    oauth_state._secret.cache_clear()                                           # "a restart"
    assert oauth_state.verify(token) == ANU


def test_the_callback_refuses_a_forged_state_before_anything_is_exchanged(monkeypatch):
    from app.services import google_calendar
    from main import app
    monkeypatch.setattr(google_calendar, "exchange_code", lambda code: pytest.fail("a forged callback must not reach Google"))
    client = TestClient(app)
    for forged in (ANU, "v1.x.y", None):
        params = {"code": "attackers-own-code", **({"state": forged} if forged else {})}
        page = client.get("/calendar/google/callback", params=params).text
        assert "Not connected" in page or "cancelled" in page


def test_the_connect_link_carries_a_state_that_verifies_to_that_user(monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from app.services import google_calendar
    from main import app
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "secret")
    url = TestClient(app).get("/calendar/google/connect", params={"user_id": ANU}).json()["auth_url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    assert state != ANU and oauth_state.verify(state) == ANU
