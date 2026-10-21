"""Settings for the Luma events service.

Luma's MCP server only allows browser OAuth with a Client ID Metadata Document
(CIMD): no API keys, no client registration. The CIMD JSON is public and holds
no secret; its redirect URI must match the callback port exactly.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MCP_URL = "https://mcp.luma.com"
# Hosted on GitHub Pages from the public repo alberto-avila/luma-mcp-client.
DEFAULT_CLIENT_METADATA_URL = "https://alberto-avila.github.io/luma-mcp-client/oauth/luma-client.json"
DEFAULT_CALLBACK_PORT = 8765
DEFAULT_CITY = "Chicago"
DEFAULT_TOKEN_DIR = Path(__file__).resolve().parent.parent / ".luma_tokens"   # git-ignored


def mcp_url() -> str:
    return os.getenv("LUMA_MCP_URL", DEFAULT_MCP_URL)


def client_metadata_url() -> str:
    return os.getenv("LUMA_CLIENT_METADATA_URL", DEFAULT_CLIENT_METADATA_URL)


def callback_port() -> int:
    return int(os.getenv("LUMA_CALLBACK_PORT", str(DEFAULT_CALLBACK_PORT)))


def token_dir() -> Path:
    """Where the SeatAll Luma account's sign-in is saved. It can act as that account: keep it private."""
    return Path(os.getenv("LUMA_TOKEN_DIR") or DEFAULT_TOKEN_DIR)
