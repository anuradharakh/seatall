"""The API proves who it is to a private booking service (Cloud Run) with a Google ID token; locally it sends none."""

import pytest

from app.services import booking_provider as bp


class FakeResponse:
    status_code = 200
    text = "{}"

    def json(self):
        return {"ok": True}


class FakeCreds:
    """Stands in for google-auth's ID-token credentials: valid until `expire()`, a new token on each refresh."""

    def __init__(self):
        self.token, self.valid, self.refreshes = None, False, 0

    def refresh(self, _request):
        self.refreshes += 1
        self.token, self.valid = f"token-{self.refreshes}", True

    def expire(self):
        self.valid = False


class Sent(list):
    """The requests made, plus `made`: the audiences a token was asked for."""
    made: list


@pytest.fixture
def sent(monkeypatch):
    """Every request the client makes, and a fake token source (one credentials object per audience)."""
    calls, made = Sent(), []
    monkeypatch.setattr(bp.requests, "request", lambda method, url, headers=None, **kw: calls.append((url, headers or {})) or FakeResponse())

    def fake_fetch(audience):
        made.append(audience)
        return FakeCreds()
    monkeypatch.setattr("google.oauth2.id_token.fetch_id_token_credentials", fake_fetch)
    monkeypatch.setenv("BOOKING_PROVIDER_URL", "https://booking.example.run.app/")
    monkeypatch.delenv("BOOKING_PROVIDER_KEY", raising=False)
    monkeypatch.delenv("BOOKING_PROVIDER_AUTH", raising=False)
    bp._credentials.clear()
    calls.made = made
    return calls


def test_no_token_by_default(sent):
    bp.availability("v1", "2026-12-01", 2)
    assert "Authorization" not in sent[0][1] and sent.made == []             # local runs never touch Google


def test_with_google_auth_the_call_carries_a_token_for_the_provider_and_the_service_key(sent, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_AUTH", "google")
    monkeypatch.setenv("BOOKING_PROVIDER_KEY", "the-service-key")
    bp.availability("v1", "2026-12-01", 2)
    url, headers = sent[0]
    assert url.startswith("https://booking.example.run.app/v1/availability")
    assert headers["Authorization"] == "Bearer token-1" and headers["X-Service-Key"] == "the-service-key"
    assert sent.made == ["https://booking.example.run.app"]                  # the audience is the provider's own address


def test_a_valid_token_is_reused_and_an_expired_one_is_refreshed(sent, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_AUTH", "google")
    bp.availability("v1", "2026-12-01", 2)
    bp.availability("v1", "2026-12-02", 2)
    assert [h["Authorization"] for _, h in sent] == ["Bearer token-1", "Bearer token-1"] and len(sent.made) == 1
    bp._credentials["https://booking.example.run.app"].expire()
    bp.availability("v1", "2026-12-03", 2)
    assert sent[2][1]["Authorization"] == "Bearer token-2" and len(sent.made) == 1


def test_no_token_means_the_provider_is_unavailable_not_a_crash(sent, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_AUTH", "google")
    monkeypatch.setattr("google.oauth2.id_token.fetch_id_token_credentials",
                        lambda audience: (_ for _ in ()).throw(RuntimeError("no metadata server")))
    with pytest.raises(bp.ProviderUnavailable, match="Google ID token"):
        bp.availability("v1", "2026-12-01", 2)
    assert sent == []                                                        # nothing was sent without the token


def test_the_setting_is_case_insensitive_and_anything_else_means_off(sent, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_AUTH", "Google")
    bp.availability("v1", "2026-12-01", 2)
    assert "Authorization" in sent[0][1]
    monkeypatch.setenv("BOOKING_PROVIDER_AUTH", "none")
    bp.availability("v1", "2026-12-01", 2)
    assert "Authorization" not in sent[1][1]
