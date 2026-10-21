"""Settings for the Social Event Indexer Agent.

Every value has a working local default, so the app runs with no environment
setup. Override with the environment variables listed in README.md.
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal


APP_VERSION = "0.1.0"
APP_ROOT = Path(__file__).resolve().parent.parent

SUPPORTED_PROTOCOLS = ("PACT-1.0",)
SOCIAL_FEED_READ = "social_feed:read"
REQUIRED_SCOPES = (SOCIAL_FEED_READ,)
# PACT §5.2: scopes are published as id -> description, and the description is
# shown to the user verbatim on the consent screen, so it is written for them.
SCOPE_DESCRIPTIONS = {
    SOCIAL_FEED_READ: (
        "Read posts, stories, and event invites in your linked Instagram and "
        "Threads accounts to find upcoming local events. Read-only: nothing is "
        "posted, liked, followed, or booked."
    ),
}


@dataclass(frozen=True)
class InternalUser:
    user_id: str
    display_name: str
    home_city: str


# The four internal testers. IDs match apps/api/app/data/mock_users.py so the
# two services can be joined later without a mapping table.
INTERNAL_USERS = (
    InternalUser("user_001", "Alberto", "Chicago, IL"),
    InternalUser("user_002", "Beste", "Chicago, IL"),
    InternalUser("user_003", "Minhae", "Chicago, IL"),
    InternalUser("user_004", "Anu", "Chicago, IL"),
)

GatewayMode = Literal["simulated", "live"]


@dataclass(frozen=True)
class Settings:
    agent_id: str = "seatall-social-event-indexer"
    agent_name: str = "Social Event Indexer Agent"
    public_base_url: str = "http://127.0.0.1:8095"
    store_path: Path = APP_ROOT / "data" / "store.json"
    # Issuer of PACT grants and receipts. The reserved `.invalid` TLD (RFC 2606)
    # keeps the mock value from being mistaken for a real Meta endpoint.
    muse_issuer: str = "https://mock-muse.invalid"
    # When set, grants and receipts are verified against this JWKS (ES256/RS256)
    # instead of the mock HS256 secret below.
    pact_jwks_url: str | None = None
    # Dev-only HS256 secrets for the mock flow. Never reuse these anywhere real.
    mock_pact_signing_key: str = "dev-only-mock-pact-signing-key-0123456789"
    agent_signing_key: str = "dev-only-mock-agent-signing-key-0123456789"
    # "simulated" answers A2A calls in-process with no network traffic;
    # "live" POSTs to the URL built from the template.
    muse_gateway_mode: GatewayMode = "simulated"
    muse_gateway_url_template: str = "https://meta.ai/{muse_agent_id}/a2a-gateway"
    muse_timeout_seconds: float = 20.0
    clock_skew_seconds: int = 30  # PACT §3.2 allows at most 30 s
    enable_debug_routes: bool = True
    internal_users: tuple[InternalUser, ...] = INTERNAL_USERS


def load_settings() -> Settings:
    """Build Settings from environment variables, falling back to the defaults."""
    defaults = Settings()
    env = os.environ.get

    mode = env("MUSE_GATEWAY_MODE", defaults.muse_gateway_mode)
    if mode not in ("simulated", "live"):
        raise ValueError(f"MUSE_GATEWAY_MODE must be 'simulated' or 'live', not {mode!r}.")
    template = env("MUSE_GATEWAY_URL_TEMPLATE", defaults.muse_gateway_url_template)
    if "{muse_agent_id}" not in template:
        raise ValueError("MUSE_GATEWAY_URL_TEMPLATE must contain '{muse_agent_id}'.")

    return Settings(
        agent_id=env("MUSE_A2A_AGENT_ID", defaults.agent_id),
        public_base_url=env("MUSE_A2A_PUBLIC_BASE_URL", defaults.public_base_url),
        store_path=Path(env("MUSE_A2A_STORE_PATH", str(defaults.store_path))),
        muse_issuer=env("PACT_MUSE_ISSUER", defaults.muse_issuer),
        pact_jwks_url=env("PACT_JWKS_URL") or None,
        mock_pact_signing_key=env("PACT_MOCK_SIGNING_KEY", defaults.mock_pact_signing_key),
        agent_signing_key=env("MUSE_A2A_AGENT_SIGNING_KEY", defaults.agent_signing_key),
        muse_gateway_mode=mode,
        muse_gateway_url_template=template,
        muse_timeout_seconds=float(env("MUSE_GATEWAY_TIMEOUT_SECONDS", defaults.muse_timeout_seconds)),
        enable_debug_routes=env("MUSE_A2A_DEBUG_ROUTES", "true").strip().lower() in {"1", "true", "yes"},
    )


@lru_cache
def get_settings() -> Settings:
    return load_settings()
