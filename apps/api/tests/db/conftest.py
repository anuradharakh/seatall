"""Shared fixture: a migrated and seeded seatall_test database (never Cloud SQL)."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from app.env import load_env

load_env()

API_DIR = Path(__file__).resolve().parents[2]
TEST_URL = os.getenv("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def test_db_url():
    """TEST_DATABASE_URL if it is a reachable local database; skips otherwise."""
    if not TEST_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    if "5433" in TEST_URL:
        pytest.fail("TEST_DATABASE_URL looks like Cloud SQL — refusing")
    eng = create_engine(TEST_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        with eng.connect():
            pass
    except OperationalError:
        pytest.skip("test database not reachable — run `make db-up`")
    finally:
        eng.dispose()
    return TEST_URL


@pytest.fixture(scope="module")
def seeded(test_db_url):
    eng = create_engine(TEST_URL.replace("postgresql://", "postgresql+psycopg://", 1))

    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = TEST_URL
    from app.db import session as db_session
    db_session.get_engine.cache_clear()
    db_session._session_factory.cache_clear()

    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    from scripts.seed import seed
    from app.data import directory
    first = seed({})          # no Gmail overrides in tests
    second = seed({})         # idempotent
    directory.refresh()
    yield eng, first, second

    command.downgrade(cfg, "base")
    directory.refresh()
    db_session.get_engine.cache_clear()
    db_session._session_factory.cache_clear()
    if previous is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = previous
    eng.dispose()
