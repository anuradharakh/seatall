"""Luma settings (Alberto's, trimmed: the database settings now live in app/config.py).

Luma's MCP server only allows browser OAuth with a Client ID Metadata Document (CIMD): no API keys, no client
registration. The CIMD JSON is public and holds no secret; its redirect URI must match the callback port exactly.
"""

import os
from pathlib import Path

from app import config as _core  # noqa: F401  (loads apps/events/.env first)

DEFAULT_MCP_URL = "https://mcp.luma.com"
# Hosted on GitHub Pages from the public repo alberto-avila/luma-mcp-client.
DEFAULT_CLIENT_METADATA_URL = "https://alberto-avila.github.io/luma-mcp-client/oauth/luma-client.json"
DEFAULT_CALLBACK_PORT = 8765
DEFAULT_CITY = "Chicago"
DEFAULT_TOKEN_DIR = Path(__file__).resolve().parents[3] / ".luma_tokens"        # apps/events/.luma_tokens, git-ignored

# What the fetch sweeps: Luma returns at most 10 events per search, ranked by relevance, so several kinds of event over
# short windows find far more than one search.
SYNC_QUERIES = ["live music", "comedy", "food", "wine", "art", "dance party", "run club", "tech", "film", "wellness"]
SYNC_WINDOW_DAYS = 7     # one search per query per window

# Our category for what a query found (Luma has no category of its own). Used only when the title names none: Luma's
# search is loose ("art" also finds founder panels), so the title is the better hint. `wellness` has no category: it
# finds yoga classes and breathwork, but also a 5K and a brunch, so those keep whatever their other query or title says.
QUERY_CATEGORY = {"live music": "music", "jazz": "music", "concert": "music", "comedy": "comedy_theatre", "food": "food_drink", "wine": "food_drink",
                  "art": "arts_culture", "dance party": "music", "run club": "social", "film": "arts_culture"}
# When the title names no category and several queries found the event, the most specific query wins (not the alphabet).
QUERY_ORDER = ["comedy", "jazz", "concert", "live music", "film", "run club", "wine", "food", "dance party", "art"]
# A query whose events are work events: found by it even once, the event is `other` (dropped by the scope filter).
WORK_QUERIES = {"tech"}


def mcp_url() -> str:
    return os.getenv("LUMA_MCP_URL", DEFAULT_MCP_URL)


def client_metadata_url() -> str:
    return os.getenv("LUMA_CLIENT_METADATA_URL", DEFAULT_CLIENT_METADATA_URL)


def callback_port() -> int:
    return int(os.getenv("LUMA_CALLBACK_PORT", str(DEFAULT_CALLBACK_PORT)))


def token_dir() -> Path:
    """Where the SeatAll Luma account's sign-in is saved. It can act as that account: keep it private."""
    return Path(os.getenv("LUMA_TOKEN_DIR") or DEFAULT_TOKEN_DIR)


def token_store_kind() -> str:
    """`file` (default: .luma_tokens on this machine) or `gcp` (Secret Manager secret LUMA_OAUTH, for Cloud Run)."""
    kind = os.getenv("LUMA_TOKEN_STORE", "file").lower()
    if kind not in ("file", "gcp"):
        raise ValueError("LUMA_TOKEN_STORE must be 'file' or 'gcp'")
    return kind
