"""Settings for the Muse webhook (Alberto's, trimmed). Webhook tokens live in the database (app/sources/muse/store.py), as hashes.

A request proves which user it is for with its token, either in the URL (``/v1/inbox/<token>``, for webhook settings that
only take a URL) or as ``Authorization: Bearer <token>``. Issue tokens with ``python -m scripts.muse_show_urls <base url>``.
"""

import os
from dataclasses import dataclass


# Same IDs as apps/api/app/data/mock_users.py.
INTERNAL_USERS = {"user_001": "Alberto", "user_002": "Beste", "user_003": "Minhae", "user_004": "Anu"}


@dataclass(frozen=True)
class Settings:
    timezone: str = "America/Chicago"
    max_body_bytes: int = 256_000


def load_settings() -> Settings:
    defaults = Settings()
    return Settings(
        timezone=os.getenv("MUSE_WEBHOOK_TIMEZONE", defaults.timezone),
    )
