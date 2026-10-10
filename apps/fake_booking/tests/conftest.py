"""Shared fixtures: a real Postgres schema for tests that need one.

Tests run against the `booking` schema of `seatall_test` (see docker-compose.yml);
start it with `make db-up`. The role and schema are created by scripts.setup_database.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import get_url
from scripts.setup_database import setup

ROOT = Path(__file__).resolve().parent.parent
APP_URL = get_url("TEST_BOOKING_DATABASE_URL")
ADMIN_URL = get_url("TEST_BOOKING_ADMIN_DATABASE_URL")
# The service under test must use the test database, never the development one.
os.environ["BOOKING_DATABASE_URL"] = APP_URL


def alembic_config() -> Config:
    os.environ["ALEMBIC_BOOKING_URL"] = APP_URL
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


@pytest.fixture(scope="session")
def booking_db():
    """Engine for the booking role with the schema migrated to head."""
    setup(ADMIN_URL, APP_URL)
    command.upgrade(alembic_config(), "head")
    engine = create_engine(APP_URL, pool_size=3)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def admin_db():
    engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    yield engine
    engine.dispose()


TRUNCATE_ALL = (
    "TRUNCATE booking.reservation_events, booking.charges, booking.idempotency_records, "
    "booking.reservations, booking.holds, booking.slots, booking.slot_templates, booking.venues "
    "RESTART IDENTITY"
)


@pytest.fixture(autouse=True)
def empty_database(booking_db):
    """Every test starts with no venues, holds or reservations."""
    with booking_db.begin() as conn:
        conn.execute(text(TRUNCATE_ALL))


def query(sql: str, **params) -> list[dict]:
    """Read rows straight from the database (for assertions about stored state)."""
    from app.db import get_engine

    with get_engine().connect() as conn:
        return [dict(r) for r in conn.execute(text(sql), params).mappings()]
