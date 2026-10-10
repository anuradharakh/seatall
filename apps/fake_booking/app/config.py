"""Settings for the booking service: database URLs and environment name.

Local defaults point at the Docker Postgres from the repo's docker-compose.yml.
Outside `local`, the URL must be set explicitly.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

LOCAL_DEFAULTS = {
    "BOOKING_DATABASE_URL": "postgresql+psycopg://booking_app:booking_app@localhost:5432/seatall",
    "BOOKING_ADMIN_DATABASE_URL": "postgresql+psycopg://seatall:seatall@localhost:5432/seatall",
    "TEST_BOOKING_DATABASE_URL": "postgresql+psycopg://booking_app:booking_app@localhost:5432/seatall_test",
    "TEST_BOOKING_ADMIN_DATABASE_URL": "postgresql+psycopg://seatall:seatall@localhost:5432/seatall_test",
}
SCHEMA = "booking"


def booking_env() -> str:
    return os.getenv("BOOKING_ENV", "local").lower()


def _normalize(url: str) -> str:
    """Make sure SQLAlchemy uses the psycopg 3 driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_url(name: str = "BOOKING_DATABASE_URL") -> str:
    url = os.getenv(name)
    if not url:
        if booking_env() != "local":
            raise RuntimeError(f"{name} must be set when BOOKING_ENV is {booking_env()!r}.")
        url = LOCAL_DEFAULTS[name]
    return _normalize(url)
