"""Shared fixtures: a real Postgres schema for the tests that need one.

DB tests run against the `luma` schema of `seatall_test` (see docker-compose.yml);
start it with `make db-up`. The role and schema are created by scripts.setup_database.
The offline tests (normalize, auth) don't use these fixtures.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import get_url

ROOT = Path(__file__).resolve().parent.parent
APP_URL = get_url("TEST_LUMA_DATABASE_URL")
ADMIN_URL = get_url("TEST_LUMA_ADMIN_DATABASE_URL")
# Code under test must use the test database, never the development one.
os.environ["LUMA_DATABASE_URL"] = APP_URL


def alembic_config() -> Config:
    os.environ["ALEMBIC_LUMA_URL"] = APP_URL
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


@pytest.fixture(scope="session")
def luma_db():
    """Engine for the luma_app role with the schema migrated to head."""
    from scripts.setup_database import setup

    setup(ADMIN_URL, APP_URL)
    command.upgrade(alembic_config(), "head")
    engine = create_engine(APP_URL, pool_size=2, connect_args={"options": "-c timezone=UTC"})
    yield engine
    engine.dispose()


@pytest.fixture
def empty_luma(luma_db):
    """No events and no sync runs."""
    with luma_db.begin() as conn:
        conn.execute(text("TRUNCATE luma.events, luma.sync_runs RESTART IDENTITY"))
    return luma_db
