"""Read-only access to Luma's MCP server (https://mcp.luma.com).

Ported from the Luma Test prototype (luma_agent.py): the OAuth fixes and the
CIMD check are unchanged; the LangChain adapter and Ollama agent are dropped,
the service calls the discovery tool directly.
"""

import json
import webbrowser
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, AsyncIterator
from urllib.error import URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import urlopen

from fastmcp import Client
from fastmcp.client.auth import OAuth

from app import config

SEARCH_TOOL = "search_events"


class LumaOAuth(OAuth):
    """Handle Luma's query URL without FastMCP's failing HTTP preflight."""

    async def redirect_handler(self, authorization_url: str) -> None:
        parts = urlsplit(authorization_url)
        if parts.hostname == "luma.com" and parts.path == "/oauth/consent":
            # Luma's advertised endpoint already has ?credential_type=personal.
            # The installed MCP SDK appends ?response_type= instead of &.
            query = parts.query.replace("?response_type=", "&response_type=", 1)
            authorization_url = urlunsplit(parts._replace(query=query))
        # FastMCP GETs this URL before opening a browser. Luma returns 404 to
        # that non-browser request, so let the user's browser handle sign-in.
        if not webbrowser.open(authorization_url):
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


@asynccontextmanager
async def connect() -> AsyncIterator[tuple[Client, LumaOAuth]]:
    """An open MCP session as the SeatAll Luma account (opens a browser to sign in)."""
    metadata_url, port = config.client_metadata_url(), config.callback_port()
    check_client_metadata(metadata_url, port)
    auth = LumaOAuth(client_metadata_url=metadata_url, callback_port=port)
    async with Client(config.mcp_url(), auth=auth) as client:
        yield client, auth


async def search_events(client: Client, args: dict[str, Any]):
    """Call Luma's search tool; errors come back in the result instead of raising."""
    return await client.call_tool(SEARCH_TOOL, args, raise_on_error=False)
