"""Settings for the Muse webhook (Alberto's, trimmed).

One Muse account sends every event, so there is one secret, MUSE_WEBHOOK_TOKEN: apps/events/.env locally, Secret Manager
in prod (read through app.secrets, like the other keys). A request proves it is Muse with that token, either in the URL
(``/v1/inbox/<token>``, for webhook settings that only take a URL) or as ``Authorization: Bearer <token>``.
Make one with:  python -c "import secrets; print(secrets.token_urlsafe(32))"

Where a delivery goes, MUSE_INBOX: `db` (default) writes it to Postgres as it arrives; `gcs` saves it as a file in the
bucket MUSE_INBOX_BUCKET for `muse-pull` to load later (Cloud Run before Cloud SQL, docs/events/MUSE_HOSTING_PLAN.md).
"""

import hmac
import logging
import os
from dataclasses import dataclass

from app.secrets import SecretUnavailable, get_secret

log = logging.getLogger("muse_webhook")

SENDER = "muse"                   # every delivery is stored under this one sender
MIN_TOKEN_LENGTH = 32             # token_urlsafe(32) gives 43 characters; anything shorter is refused, never accepted
INBOX_MODES = ("db", "gcs")


@dataclass(frozen=True)
class Settings:
    timezone: str = "America/Chicago"
    max_body_bytes: int = 256_000
    token: str | None = None
    inbox: str = "db"
    bucket: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.token) and len(self.token) >= MIN_TOKEN_LENGTH

    def accepts(self, token: str | None) -> bool:
        return self.configured and bool(token) and hmac.compare_digest(token.encode(), self.token.encode())


def load_settings() -> Settings:
    """Raises ValueError on a MUSE_INBOX we don't know or `gcs` without a bucket, so the service refuses to start."""
    defaults = Settings()
    inbox = os.getenv("MUSE_INBOX", defaults.inbox).strip().lower()
    if inbox not in INBOX_MODES:
        raise ValueError(f"MUSE_INBOX must be one of {', '.join(INBOX_MODES)}, not {inbox!r}")
    bucket = os.getenv("MUSE_INBOX_BUCKET", "").strip() or None
    if inbox == "gcs" and not bucket:
        raise ValueError("MUSE_INBOX=gcs needs MUSE_INBOX_BUCKET")
    try:
        token = get_secret("MUSE_WEBHOOK_TOKEN")
    except SecretUnavailable as exc:
        log.error("Muse webhook has no token, every delivery will be refused: %s", exc)
        token = None
    if token and len(token) < MIN_TOKEN_LENGTH:
        log.error("MUSE_WEBHOOK_TOKEN is shorter than %d characters, every delivery will be refused", MIN_TOKEN_LENGTH)
    return Settings(timezone=os.getenv("MUSE_WEBHOOK_TIMEZONE", defaults.timezone), token=token, inbox=inbox, bucket=bucket)
