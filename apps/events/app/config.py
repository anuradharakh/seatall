"""Settings for the events service: database URLs and environment name.

Local defaults point at the Docker Postgres from the repo's docker-compose.yml.
Outside `local`, the URL must be set explicitly. Real values live in apps/events/.env (git-ignored).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

LOCAL_DEFAULTS = {
    "EVENTS_DATABASE_URL": "postgresql+psycopg://events_app:events_app@localhost:5432/seatall",
    "EVENTS_ADMIN_DATABASE_URL": "postgresql+psycopg://seatall:seatall@localhost:5432/seatall",
    "EVENTS_READER_DATABASE_URL": "postgresql+psycopg://events_reader:events_reader@localhost:5432/seatall",
    "TEST_EVENTS_DATABASE_URL": "postgresql+psycopg://events_app:events_app@localhost:5432/seatall_test",
    "TEST_EVENTS_ADMIN_DATABASE_URL": "postgresql+psycopg://seatall:seatall@localhost:5432/seatall_test",
    "TEST_EVENTS_READER_DATABASE_URL": "postgresql+psycopg://events_reader:events_reader@localhost:5432/seatall_test",
}
SCHEMA = "events"


def events_env() -> str:
    return os.getenv("EVENTS_ENV", "local").lower()


def _normalize(url: str) -> str:
    """Make sure SQLAlchemy uses the psycopg 3 driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_url(name: str = "EVENTS_DATABASE_URL") -> str:
    url = os.getenv(name)
    if not url:
        if events_env() != "local":
            raise RuntimeError(f"{name} must be set when EVENTS_ENV is {events_env()!r}.")
        url = LOCAL_DEFAULTS[name]
    return _normalize(url)
