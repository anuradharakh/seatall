"""Settings for the Luma events service.

Luma's MCP server only allows browser OAuth with a Client ID Metadata Document
(CIMD): no API keys, no client registration. The CIMD JSON is public and holds
no secret; its redirect URI must match the callback port exactly.

Stored events live in Postgres, schema `luma` (like the booking service's `booking`).
Local defaults point at the Docker Postgres from the repo's docker-compose.yml.
Outside `local`, the database URL must be set explicitly.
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

# What scripts/sync.py sweeps: Luma returns at most 10 events per search, ranked by
# relevance, so several kinds of event over short windows find far more than one search.
SYNC_QUERIES = ["live music", "comedy", "food", "wine", "art",
                "dance party", "run club", "tech", "film", "wellness"]
SYNC_DAYS = 30           # how far ahead
SYNC_WINDOW_DAYS = 7     # one search per query per window

SCHEMA = "luma"
LOCAL_DB_DEFAULTS = {
    "LUMA_DATABASE_URL": "postgresql+psycopg://luma_app:luma_app@localhost:5432/seatall",
    "LUMA_ADMIN_DATABASE_URL": "postgresql+psycopg://seatall:seatall@localhost:5432/seatall",
    "TEST_LUMA_DATABASE_URL": "postgresql+psycopg://luma_app:luma_app@localhost:5432/seatall_test",
    "TEST_LUMA_ADMIN_DATABASE_URL": "postgresql+psycopg://seatall:seatall@localhost:5432/seatall_test",
}


def mcp_url() -> str:
    return os.getenv("LUMA_MCP_URL", DEFAULT_MCP_URL)


def client_metadata_url() -> str:
    return os.getenv("LUMA_CLIENT_METADATA_URL", DEFAULT_CLIENT_METADATA_URL)


def callback_port() -> int:
    return int(os.getenv("LUMA_CALLBACK_PORT", str(DEFAULT_CALLBACK_PORT)))


def token_dir() -> Path:
    """Where the SeatAll Luma account's sign-in is saved. It can act as that account: keep it private."""
    return Path(os.getenv("LUMA_TOKEN_DIR") or DEFAULT_TOKEN_DIR)


def luma_env() -> str:
    return os.getenv("LUMA_ENV", "local").lower()


def _normalize_url(url: str) -> str:
    """Make sure SQLAlchemy uses the psycopg 3 driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_url(name: str = "LUMA_DATABASE_URL") -> str:
    url = os.getenv(name)
    if not url:
        if luma_env() != "local":
            raise RuntimeError(f"{name} must be set when LUMA_ENV is {luma_env()!r}.")
        url = LOCAL_DB_DEFAULTS[name]
    return _normalize_url(url)
