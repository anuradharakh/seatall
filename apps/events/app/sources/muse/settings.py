"""Settings and per-user webhook tokens (Alberto's, trimmed: events and deliveries now live in Postgres).

Each of the four test users gets a random secret token. A request proves which user it is for with that token, either in
the URL (``/v1/inbox/<token>``, for webhook settings that only take a URL) or as ``Authorization: Bearer <token>``.
Tokens are generated on first run and kept in data/tokens.json under apps/events, which git ignores.
"""

import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[3]          # apps/events

# Same IDs as apps/api/app/data/mock_users.py.
INTERNAL_USERS = {"user_001": "Alberto", "user_002": "Beste", "user_003": "Minhae", "user_004": "Anu"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path = APP_ROOT / "data"
    timezone: str = "America/Chicago"
    max_body_bytes: int = 256_000

    @property
    def tokens_path(self) -> Path:
        return self.data_dir / "tokens.json"


def load_settings() -> Settings:
    defaults = Settings()
    return Settings(
        data_dir=Path(os.getenv("MUSE_WEBHOOK_DATA_DIR", str(defaults.data_dir))),
        timezone=os.getenv("MUSE_WEBHOOK_TIMEZONE", defaults.timezone),
    )


def load_or_create_tokens(path: Path) -> dict[str, str]:
    """Return {user_id: token}, creating tokens for any user that lacks one."""
    tokens = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    missing = [user_id for user_id in INTERNAL_USERS if user_id not in tokens]
    for user_id in missing:
        tokens[user_id] = secrets.token_urlsafe(24)
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    return tokens
