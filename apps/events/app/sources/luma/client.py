"""Read-only access to Luma's MCP server (https://mcp.luma.com) as the SeatAll Luma account.

Ported from the Luma Test prototype (luma_agent.py): the OAuth fixes and the
CIMD check are unchanged; the LangChain adapter and Ollama agent are dropped,
the service calls the discovery tool directly.

Sign-in: scripts/authorize.py signs in once in a browser and saves the token to
config.token_dir(). Everything else connects headless with that saved token;
FastMCP renews it with the refresh token. When it can't, connect() raises
LumaNotAuthorized instead of opening a browser.
"""

import json
import webbrowser
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, AsyncIterator
from urllib.error import URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import urlopen

import httpx2
from fastmcp import Client
from fastmcp.client.auth import OAuth
from fastmcp.client.auth.oauth import TokenStorageAdapter
from key_value.aio.stores.filetree import (
    FileTreeStore,
    FileTreeV1CollectionSanitizationStrategy,
    FileTreeV1KeySanitizationStrategy,
)

from app.sources.luma import settings as config
from app.sources.luma.errors import LumaNotAuthorized, LumaUnavailable

SEARCH_TOOL = "search_events"
# The saved token can do anything the account can (create events, message guests).
# Only these tools are ever called.
ALLOWED_TOOLS = {SEARCH_TOOL, "get_self"}


class LumaOAuth(OAuth):
    """Handle Luma's query URL without FastMCP's failing HTTP preflight.

    interactive=False (the service): never start a browser sign-in, raise LumaNotAuthorized.
    open_browser=False: print the sign-in link instead (to paste into a private window).
    """

    def __init__(self, *args, interactive: bool = True, open_browser: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self.interactive = interactive
        self.open_browser = open_browser

    async def redirect_handler(self, authorization_url: str) -> None:
        if not self.interactive:
            raise LumaNotAuthorized()
        parts = urlsplit(authorization_url)
        if parts.hostname == "luma.com" and parts.path == "/oauth/consent":
            # Luma's advertised endpoint already has ?credential_type=personal.
            # The installed MCP SDK appends ?response_type= instead of &.
            query = parts.query.replace("?response_type=", "&response_type=", 1)
            authorization_url = urlunsplit(parts._replace(query=query))
        # FastMCP GETs this URL before opening a browser. Luma returns 404 to
        # that non-browser request, so let the user's browser handle sign-in.
        if not (self.open_browser and webbrowser.open(authorization_url)):
            print(f"Open this Luma authorization URL in your browser: {authorization_url}")


def check_client_metadata(metadata_url: str, callback_port: int) -> None:
    """Catch a missing or mismatched hosted CIMD file before starting OAuth."""
    try:
        with urlopen(metadata_url, timeout=10) as response:
            metadata = json.load(response)
    except (URLError, OSError, ValueError) as exc:
        raise RuntimeError(
            f"Could not read CIMD JSON at {metadata_url}. Host the file at this "
            "public HTTPS URL and check that it loads in a browser."
        ) from exc
    if not isinstance(metadata, dict) or metadata.get("client_id") != metadata_url:
        raise RuntimeError(
            f"The hosted CIMD document's client_id must exactly equal {metadata_url}."
        )
    expected_redirect = f"http://localhost:{callback_port}/callback"
    if expected_redirect not in metadata.get("redirect_uris", []):
        raise RuntimeError(
            f"The hosted CIMD document must list {expected_redirect} in "
            "redirect_uris. Update the public JSON file, then retry."
        )


def discovery_tools(tools: list) -> list:
    """Only public event discovery tools: nothing that creates or edits events."""
    matches = []
    for tool in tools:
        name = tool.name.lower()
        description = (tool.description or "").lower()
        if ("discover" in name and "event" in name) or (
            "public event" in description and ("search" in name or "discover" in name)
        ):
            matches.append(tool)
    return matches


def search_args(query: str, city: str, after: date, before: date) -> dict[str, str]:
    """Arguments for search_events: whole days, in UTC, as the prototype sent them."""
    return {
        "query": query,
        "location": city,
        "after": f"{after.isoformat()}T00:00:00Z",
        "before": f"{before.isoformat()}T23:59:59Z",
    }


# --- the saved sign-in ------------------------------------------------------

def token_store():
    """Where the saved sign-in lives: files under config.token_dir() locally (the default), or the Secret Manager secret
    LUMA_OAUTH when LUMA_TOKEN_STORE=gcp (Cloud Run has no durable disk)."""
    if config.token_store_kind() == "gcp":
        from app.sources.luma.token_store import SecretManagerStore
        return SecretManagerStore()
    return _file_token_store()


def _file_token_store() -> FileTreeStore:
    """Files under config.token_dir(); keys are sanitized (they contain URLs, invalid on Windows)."""
    directory = config.token_dir()
    directory.mkdir(parents=True, exist_ok=True)
    return FileTreeStore(
        data_directory=directory,
        key_sanitization_strategy=FileTreeV1KeySanitizationStrategy(directory=directory),
        collection_sanitization_strategy=FileTreeV1CollectionSanitizationStrategy(directory=directory),
    )


def _saved_sign_in() -> TokenStorageAdapter:
    # Same keys FastMCP's OAuth uses for this server.
    return TokenStorageAdapter(async_key_value=token_store(), server_url=config.mcp_url().rstrip("/"))


async def token_info() -> dict[str, Any]:
    """Whether a sign-in is saved (never the token itself)."""
    saved = _saved_sign_in()
    token = await saved.get_tokens()
    return {
        "signed_in": token is not None,
        "has_refresh_token": bool(token and token.refresh_token),
        "access_expires_at": await saved.get_token_expiry() if token else None,   # unix time
    }


async def sign_out() -> None:
    await _saved_sign_in().clear()


# --- connecting and calling ---------------------------------------------------

def _find(exc: BaseException, kind) -> BaseException | None:
    """The first `kind` inside exc: anyio wraps errors in groups and chains."""
    stack, seen = [exc], set()
    while stack:
        e = stack.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        if isinstance(e, kind):
            return e
        stack.extend(getattr(e, "exceptions", ()))
        stack.extend((e.__cause__, e.__context__))
    return None


@asynccontextmanager
async def connect(*, interactive: bool = False, open_browser: bool = True) -> AsyncIterator[tuple[Client, LumaOAuth]]:
    """An open MCP session as the SeatAll Luma account, using the saved sign-in.

    interactive=True (scripts/authorize.py only) may start a browser sign-in.
    """
    metadata_url, port = config.client_metadata_url(), config.callback_port()
    if interactive:
        check_client_metadata(metadata_url, port)
    auth = LumaOAuth(client_metadata_url=metadata_url, callback_port=port, token_storage=token_store(),
                     interactive=interactive, open_browser=open_browser)
    try:
        async with Client(config.mcp_url(), auth=auth) as client:
            yield client, auth
    except Exception as exc:
        if not_authorized := _find(exc, LumaNotAuthorized):
            raise not_authorized from None
        if network := _find(exc, httpx2.TransportError):
            raise LumaUnavailable(f"Couldn't reach Luma: {type(network).__name__}") from exc
        raise


async def call(client: Client, name: str, args: dict[str, Any] | None = None):
    """Call an allowed Luma tool; errors come back in the result instead of raising."""
    if name not in ALLOWED_TOOLS:
        raise PermissionError(f"The Luma tool {name!r} is not allowed (read-only: {sorted(ALLOWED_TOOLS)}).")
    return await client.call_tool(name, args or {}, raise_on_error=False)


async def search_events(client: Client, args: dict[str, Any]):
    return await call(client, SEARCH_TOOL, args)


def account_name(result) -> str | None:
    """The signed-in account's display name from get_self (nothing else, e.g. no email)."""
    texts = [b.text for b in result.content if getattr(b, "type", None) == "text"]
    try:
        body = json.loads(texts[0])
    except (IndexError, ValueError):
        return None
    if not isinstance(body, dict):
        return None
    user = body.get("user") if isinstance(body.get("user"), dict) else body
    name = user.get("name") or user.get("display_name")
    return name if isinstance(name, str) else None
