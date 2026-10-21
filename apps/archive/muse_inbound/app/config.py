"""Settings for the Social Event Inbox.

Every value has a working offline default. The only registered personal agent
is the local mock Muse, whose JWKS is a file under ``data/keys``. No setting
points at a real Meta endpoint.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


APP_VERSION = "0.1.0"
APP_ROOT = Path(__file__).resolve().parent.parent

# The reserved `.invalid` TLD (RFC 2606) keeps the mock issuer from being
# mistaken for a real Meta URL.
MOCK_MUSE_ISSUER = "https://mock-muse.invalid"


@dataclass(frozen=True)
class InternalUser:
    user_id: str
    display_name: str


# Same IDs as apps/api/app/data/mock_users.py and apps/archive/muse_a2a.
INTERNAL_USERS = (
    InternalUser("user_001", "Alberto"),
    InternalUser("user_002", "Beste"),
    InternalUser("user_003", "Minhae"),
    InternalUser("user_004", "Anu"),
)

# PACT §3.2: the user is the pair (personal agent issuer, sub), and `sub` is
# stable and opaque. These links stand in for a one-time account-linking step
# that production would need (see README, "Is a delegation grant needed?").
MOCK_ACCOUNT_LINKS = {
    (MOCK_MUSE_ISSUER, "mu_7f3a9c21e8b4"): "user_001",
    (MOCK_MUSE_ISSUER, "mu_2d81b6f0c39a"): "user_002",
    (MOCK_MUSE_ISSUER, "mu_c4e05a7d91f2"): "user_003",
    (MOCK_MUSE_ISSUER, "mu_9b3f12e6a07d"): "user_004",
}

ExtractorName = Literal["heuristic", "gemini"]


@dataclass(frozen=True)
class RegisteredAgent:
    """PACT §3.1 registration: issuer, JWKS location, assigned audience, enabled flag."""

    issuer: str
    jwks_uri: str
    audience: str
    enabled: bool = True


@dataclass(frozen=True)
class Settings:
    public_base_url: str = "http://127.0.0.1:8096"
    store_path: Path = APP_ROOT / "data" / "store.json"
    keys_dir: Path = APP_ROOT / "data" / "keys"
    timezone: str = "America/Chicago"
    event_extractor: ExtractorName = "heuristic"
    max_message_chars: int = 20_000
    enable_debug_routes: bool = True
    internal_users: tuple[InternalUser, ...] = INTERNAL_USERS
    account_links: dict[tuple[str, str], str] = field(default_factory=lambda: dict(MOCK_ACCOUNT_LINKS))

    @property
    def interface_url(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/a2a"

    @property
    def mock_muse_jwks_path(self) -> Path:
        return self.keys_dir / "mock_muse_jwks.json"

    def registered_agents(self) -> dict[str, RegisteredAgent]:
        # The assigned audience is our A2A interface URL, as in PACT's examples.
        mock = RegisteredAgent(
            issuer=MOCK_MUSE_ISSUER,
            jwks_uri=self.mock_muse_jwks_path.resolve().as_uri(),
            audience=self.interface_url,
        )
        return {mock.issuer: mock}


def load_settings() -> Settings:
    """Build Settings from environment variables, falling back to the defaults."""
    defaults = Settings()
    env = os.environ.get
    extractor = env("EVENT_EXTRACTOR", defaults.event_extractor)
    if extractor not in ("heuristic", "gemini"):
        raise ValueError(f"EVENT_EXTRACTOR must be 'heuristic' or 'gemini', not {extractor!r}.")
    return Settings(
        public_base_url=env("MUSE_INBOUND_PUBLIC_BASE_URL", defaults.public_base_url),
        store_path=Path(env("MUSE_INBOUND_STORE_PATH", str(defaults.store_path))),
        keys_dir=Path(env("MUSE_INBOUND_KEYS_DIR", str(defaults.keys_dir))),
        timezone=env("MUSE_INBOUND_TIMEZONE", defaults.timezone),
        event_extractor=extractor,
        enable_debug_routes=env("MUSE_INBOUND_DEBUG_ROUTES", "true").strip().lower() in {"1", "true", "yes"},
    )
