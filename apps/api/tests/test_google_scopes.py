"""SeatAll asks Google for free/busy only — never for permission to read event details."""

from urllib.parse import parse_qs, urlparse

import pytest

from app.services import google_calendar as gc

FREEBUSY = "https://www.googleapis.com/auth/calendar.freebusy"
CALENDARLIST = "https://www.googleapis.com/auth/calendar.calendarlist.readonly"


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "client-secret")


def test_the_requested_scopes_are_exactly_free_busy_and_the_calendar_list():
    assert gc.SCOPES.split() == ["openid", "email", FREEBUSY, CALENDARLIST]


def test_nothing_that_can_read_event_details_is_requested():
    for scope in gc.SCOPES.split():
        assert not scope.endswith(("/calendar", "/calendar.readonly", "/calendar.events", "/calendar.events.readonly"))
    assert "calendar.readonly" not in gc.SCOPES


def test_the_consent_url_asks_for_those_scopes_only_and_does_not_merge_earlier_grants():
    params = parse_qs(urlparse(gc.build_auth_url(state="s", login_hint="a@gmail.com")).query)
    assert params["scope"] == [gc.SCOPES]
    assert params["access_type"] == ["offline"] and params["prompt"] == ["consent"]       # a refresh token, every time
    assert "include_granted_scopes" not in params                                          # an old broader grant must not ride along


class Response:
    def __init__(self, body, ok=True):
        self._body, self.ok, self.status_code = body, ok, 200 if ok else 400

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


def exchange(monkeypatch, granted):
    body = {"access_token": "a", "refresh_token": "r", "scope": granted}
    monkeypatch.setattr(gc.requests, "post", lambda *a, **k: Response(body))
    monkeypatch.setattr(gc.requests, "get", lambda *a, **k: Response({"email": "x@gmail.com"}))
    return gc.exchange_code("code")


def test_a_connection_is_accepted_only_when_both_permissions_were_approved(monkeypatch):
    tok = exchange(monkeypatch, f"openid email {FREEBUSY} {CALENDARLIST}")
    assert tok["refresh_token"] == "r" and tok["email"] == "x@gmail.com"
    for partial in (f"openid email {FREEBUSY}", f"openid email {CALENDARLIST}", "openid email"):
        with pytest.raises(gc.ScopeNotGranted) as exc:
            exchange(monkeypatch, partial)
        assert "keep all the boxes ticked" in str(exc.value)


def test_the_free_busy_call_asks_google_for_busy_times_only(monkeypatch):
    sent = {}
    monkeypatch.setattr(gc.requests, "post", lambda url, **k: sent.update(url=url, **k) or Response(
        {"calendars": {"primary": {"busy": [{"start": "s", "end": "e", "summary": "SECRET MEETING"}]},
                       "gone": {"errors": [{"reason": "notFound"}]}}}))
    busy = gc.free_busy("tok", "a", "b", ["primary", "gone"])
    assert sent["url"] == gc.FREEBUSY_URI and sent["headers"]["Authorization"] == "Bearer tok"
    assert busy == [{"start": "s", "end": "e"}]                         # even if a title ever came back, only the times are kept


def test_unticking_a_permission_gives_a_clear_message_and_stores_nothing(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app

    def partial(code):
        raise gc.ScopeNotGranted("SeatAll needs both calendar permissions (calendarlist.readonly was not approved). Connect again and keep all the boxes ticked.")

    monkeypatch.setattr(gc, "exchange_code", partial)
    from app.security import oauth_state
    page = TestClient(app).get("/calendar/google/callback", params={"code": "c", "state": oauth_state.issue("00000000-0000-0000-0000-000000000000")}).text
    assert "keep all the boxes ticked" in page and "Calendar connected" not in page
