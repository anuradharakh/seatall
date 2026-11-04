"""Settings for the Muse webhook (Alberto's, trimmed).

One Muse account sends every event, so there is one secret, MUSE_WEBHOOK_TOKEN: apps/events/.env locally, Secret Manager
in prod (read through app.secrets, like the other keys). A request proves it is Muse with that token, either in the URL
(``/v1/inbox/<token>``, for webhook settings that only take a URL) or as ``Authorization: Bearer <token>``.
Make one with:  python -c "import secrets; print(secrets.token_urlsafe(32))"
"""

import hmac
import logging
import os
from dataclasses import dataclass

from app.secrets import SecretUnavailable, get_secret

log = logging.getLogger("muse_webhook")

SENDER = "muse"                   # every delivery is stored under this one sender
MIN_TOKEN_LENGTH = 32             # token_urlsafe(32) gives 43 characters; anything shorter is refused, never accepted


@dataclass(frozen=True)
class Settings:
    timezone: str = "America/Chicago"
    max_body_bytes: int = 256_000
    token: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.token) and len(self.token) >= MIN_TOKEN_LENGTH

    def accepts(self, token: str | None) -> bool:
        return self.configured and bool(token) and hmac.compare_digest(token.encode(), self.token.encode())


def load_settings() -> Settings:
    defaults = Settings()
    try:
        token = get_secret("MUSE_WEBHOOK_TOKEN")
    except SecretUnavailable as exc:
        log.error("Muse webhook has no token, every delivery will be refused: %s", exc)
        token = None
    if token and len(token) < MIN_TOKEN_LENGTH:
        log.error("MUSE_WEBHOOK_TOKEN is shorter than %d characters, every delivery will be refused", MIN_TOKEN_LENGTH)
    return Settings(timezone=os.getenv("MUSE_WEBHOOK_TIMEZONE", defaults.timezone), token=token)
