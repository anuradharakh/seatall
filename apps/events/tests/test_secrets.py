"""Secrets: environment first, then Secret Manager; never a value in a message (fake client, no Google call)."""

import pytest

from app import secrets
from app.secrets import SecretUnavailable, get_secret


class Payload:
    def __init__(self, data):
        self.data = data


class Response:
    def __init__(self, value):
        self.payload = Payload(value.encode())


class FakeClient:
    def __init__(self, values=None, fail=None):
        self.values, self.fail, self.requests = values or {}, fail, []

    def access_secret_version(self, request):
        self.requests.append(request["name"])
        if self.fail:
            raise self.fail
        return Response(self.values[request["name"].split("/")[3]])


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    secrets._cache.clear()
    monkeypatch.setenv("GCP_PROJECT_ID", "my-project")
    yield
    secrets._cache.clear()


def test_the_environment_wins_and_google_is_not_asked(monkeypatch):
    monkeypatch.setenv("EVENTS_SECRETS", "auto")
    monkeypatch.setenv("XAI_API_KEY", " from-env ")
    client = FakeClient({"XAI_API_KEY": "from-gcp"})
    assert get_secret("XAI_API_KEY", client) == "from-env" and client.requests == []


def test_without_the_variable_it_is_read_from_secret_manager_once(monkeypatch):
    monkeypatch.setenv("EVENTS_SECRETS", "auto")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    client = FakeClient({"XAI_API_KEY": "from-gcp\n"})
    assert get_secret("XAI_API_KEY", client) == "from-gcp" and get_secret("XAI_API_KEY", client) == "from-gcp"
    assert client.requests == ["projects/my-project/secrets/XAI_API_KEY/versions/latest"]      # latest version, asked once


def test_gcp_mode_ignores_the_environment_and_env_mode_ignores_google(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "from-env")
    monkeypatch.setenv("EVENTS_SECRETS", "gcp")
    assert get_secret("XAI_API_KEY", FakeClient({"XAI_API_KEY": "from-gcp"})) == "from-gcp"
    secrets._cache.clear()
    monkeypatch.setenv("EVENTS_SECRETS", "env")
    monkeypatch.delenv("XAI_API_KEY")
    client = FakeClient({"XAI_API_KEY": "from-gcp"})
    with pytest.raises(SecretUnavailable, match="not set in the environment"):
        get_secret("XAI_API_KEY", client)
    assert client.requests == []


def test_failures_say_what_to_do_and_never_contain_a_value(monkeypatch):
    monkeypatch.setenv("EVENTS_SECRETS", "auto")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    with pytest.raises(SecretUnavailable) as err:
        get_secret("XAI_API_KEY", FakeClient(fail=PermissionError("403 secret-value-in-detail")))
    assert "application-default login" in str(err.value) and "secret-value-in-detail" not in str(err.value)
    with pytest.raises(SecretUnavailable, match="empty"):
        get_secret("SEATGEEK_CLIENT_ID", FakeClient({"SEATGEEK_CLIENT_ID": "  "}))


def test_the_grok_adapter_takes_its_key_from_secret_manager_when_the_variable_is_missing(monkeypatch):
    from datetime import date
    from app.adapters.base import Window
    from app.adapters.grok import GrokAdapter, GrokError
    monkeypatch.setenv("EVENTS_SECRETS", "auto")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    seen = []
    monkeypatch.setattr(secrets, "_from_gcp", lambda name, client=None: "gcp-key")
    grok = GrokAdapter(post=lambda url, body, headers, timeout: seen.append(headers["Authorization"]) or {"output": []})
    grok.fetch(Window(date(2026, 11, 1), date(2026, 11, 30)))
    assert seen == ["Bearer gcp-key"]
    secrets._cache.clear()
    monkeypatch.setattr(secrets, "_from_gcp", lambda name, client=None: (_ for _ in ()).throw(SecretUnavailable("not readable")))
    with pytest.raises(GrokError, match="not readable"):
        GrokAdapter(post=lambda *a: {}).fetch(Window(date(2026, 11, 1), date(2026, 11, 30)))
