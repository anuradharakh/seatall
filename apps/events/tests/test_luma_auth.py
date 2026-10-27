"""The saved Luma sign-in and headless connect (EV2). Offline: no browser, no Luma."""

import asyncio
import json
from types import SimpleNamespace

import httpx2
import pytest
from fastmcp.client.auth.oauth import TokenStorageAdapter
from mcp.shared.auth import OAuthToken
from mcp.types import TextContent

from app.sources.luma import client as luma_client
from app.sources.luma.errors import LumaNotAuthorized, LumaUnavailable
from app.sources.luma.client import LumaOAuth, account_name, call, connect, sign_out, token_info, token_store

CONSENT = "https://luma.com/oauth/consent?credential_type=personal?response_type=code&client_id=x"


@pytest.fixture(autouse=True)
def token_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LUMA_TOKEN_DIR", str(tmp_path / "tokens"))
    return tmp_path / "tokens"


def save_token(**fields):
    adapter = TokenStorageAdapter(async_key_value=token_store(), server_url="https://mcp.luma.com")
    token = OAuthToken(access_token="secret-access", token_type="Bearer", expires_in=86400,
                       refresh_token="secret-refresh", **fields)
    asyncio.run(adapter.set_tokens(token))


def oauth(**kwargs) -> LumaOAuth:
    return LumaOAuth(client_metadata_url="https://example.org/oauth/luma-client.json", callback_port=8765, **kwargs)


# --- the saved sign-in survives a restart ------------------------------------

def test_not_signed_in_at_first():
    assert asyncio.run(token_info()) == {"signed_in": False, "has_refresh_token": False, "access_expires_at": None}


def test_saved_sign_in_is_read_back_by_a_new_store(token_dir):
    save_token()
    info = asyncio.run(token_info())    # a fresh store, as after a restart
    assert info["signed_in"] and info["has_refresh_token"]
    assert info["access_expires_at"] is not None
    assert "secret" not in json.dumps(info)    # never the token itself
    assert any(token_dir.rglob("*")), "saved to files under LUMA_TOKEN_DIR"


def test_sign_out_deletes_it():
    save_token()
    asyncio.run(sign_out())
    assert asyncio.run(token_info())["signed_in"] is False


# --- never a browser from the service -----------------------------------------

def test_headless_never_opens_a_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(luma_client.webbrowser, "open", lambda url: opened.append(url) or True)
    with pytest.raises(LumaNotAuthorized, match="scripts.luma_authorize"):
        asyncio.run(oauth(interactive=False).redirect_handler(CONSENT))
    assert opened == []


def test_interactive_fixes_lumas_url_and_opens_the_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(luma_client.webbrowser, "open", lambda url: opened.append(url) or True)
    asyncio.run(oauth().redirect_handler(CONSENT))
    assert opened == ["https://luma.com/oauth/consent?credential_type=personal&response_type=code&client_id=x"]


def test_no_browser_prints_the_link(monkeypatch, capsys):
    monkeypatch.setattr(luma_client.webbrowser, "open", lambda url: pytest.fail("must not open a browser"))
    asyncio.run(oauth(open_browser=False).redirect_handler(CONSENT))
    assert "&response_type=code" in capsys.readouterr().out


class FailingClient:
    """Stands in for fastmcp.Client: fails while connecting, as anyio would (wrapped)."""

    def __init__(self, error):
        self.error = error

    def __call__(self, *args, **kwargs):
        return self

    async def __aenter__(self):
        raise self.error

    async def __aexit__(self, *exc):
        return False


async def _open():
    async with connect():
        pass


def test_connect_reports_not_signed_in_even_when_wrapped(monkeypatch):
    wrapped = ExceptionGroup("task group", [RuntimeError("auth flow failed")])
    wrapped.exceptions[0].__cause__ = LumaNotAuthorized()
    monkeypatch.setattr(luma_client, "Client", FailingClient(wrapped))
    with pytest.raises(LumaNotAuthorized):
        asyncio.run(_open())


def test_connect_reports_luma_unreachable(monkeypatch):
    error = ExceptionGroup("task group", [httpx2.ConnectError("connection refused")])
    monkeypatch.setattr(luma_client, "Client", FailingClient(error))
    with pytest.raises(LumaUnavailable):
        asyncio.run(_open())


def test_other_errors_pass_through(monkeypatch):
    monkeypatch.setattr(luma_client, "Client", FailingClient(ValueError("bug")))
    with pytest.raises(ValueError):
        asyncio.run(_open())


# --- only read-only tools --------------------------------------------------------

@pytest.mark.parametrize("tool", ["create_event", "invite_guests", "create_blast", "update_guest_status"])
def test_write_tools_are_refused(tool):
    client = SimpleNamespace(call_tool=lambda *a, **k: pytest.fail("must not reach Luma"))
    with pytest.raises(PermissionError):
        asyncio.run(call(client, tool, {}))


def test_allowed_tool_is_called():
    calls = []

    async def call_tool(name, args, raise_on_error):
        calls.append((name, args, raise_on_error))
        return "result"

    assert asyncio.run(call(SimpleNamespace(call_tool=call_tool), "search_events", {"query": "jazz"})) == "result"
    assert calls == [("search_events", {"query": "jazz"}, False)]


# --- account name from get_self ---------------------------------------------------

def text_result(body) -> SimpleNamespace:
    return SimpleNamespace(content=[TextContent(type="text", text=body if isinstance(body, str) else json.dumps(body))])


@pytest.mark.parametrize("body,name", [
    ({"user": {"name": "SeatAll", "email": "team@example.org"}}, "SeatAll"),
    ({"name": "SeatAll", "email": "team@example.org"}, "SeatAll"),
    ({"user": {"email": "team@example.org"}}, None),
    ("not json", None),
])
def test_account_name_is_only_the_name(body, name):
    assert account_name(text_result(body)) == name
