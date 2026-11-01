"""Shared fixtures: a real Postgres schema for tests that need one.

Tests run against the `events` schema of `seatall_test` (see docker-compose.yml); start it with `make db-up`.
The role and schema are created by scripts.setup_database.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from app.config import get_url
from scripts.setup_database import setup

ROOT = Path(__file__).resolve().parent.parent
APP_URL = get_url("TEST_EVENTS_DATABASE_URL")
ADMIN_URL = get_url("TEST_EVENTS_ADMIN_DATABASE_URL")
READER_URL = get_url("TEST_EVENTS_READER_DATABASE_URL")
# The service under test must use the test database, never the development one.
os.environ["EVENTS_DATABASE_URL"] = APP_URL


def alembic_config() -> Config:
    os.environ["ALEMBIC_EVENTS_URL"] = APP_URL
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


@pytest.fixture(autouse=True)
def never_call_google(monkeypatch):
    """Tests ignore the developer's real .env and never call Google: secrets come from the environment only,
    and a test that needs Secret Manager passes a fake client."""
    for name in ("XAI_API_KEY", "XAI_MODEL", "SEATGEEK_CLIENT_ID", "GROK_HANDLES", "GROK_SPEND_CAP_USD",
                 "GROK_COOLDOWN_SECONDS", "GROK_TOOLS", "EVENTS_SCOPE", "EVENTS_RADIUS_MILES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVENTS_SECRETS", "env")


@pytest.fixture(scope="session")
def events_db():
    """Engine for the events role with the schema migrated to head."""
    setup(ADMIN_URL, APP_URL, READER_URL)
    command.upgrade(alembic_config(), "head")
    engine = create_engine(APP_URL, pool_size=3)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def reader_db(events_db):
    """Engine for the read-only role the main app uses."""
    engine = create_engine(READER_URL, pool_size=2)
    yield engine
    engine.dispose()
