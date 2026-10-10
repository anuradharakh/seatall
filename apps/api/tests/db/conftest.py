"""Shared fixture: a migrated and seeded seatall_test database (never Cloud SQL)."""

import os
import socket
import subprocess
import time
from pathlib import Path

import pytest
import requests
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from app.env import load_env

load_env()

API_DIR = Path(__file__).resolve().parents[2]
PROVIDER_DIR = API_DIR.parent / "fake_booking"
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


SERVICE_KEY = "test-service-key"


def provider_env() -> dict:
    """The provider keeps its state in Postgres: point it at the test database, never the dev one."""
    return {
        **os.environ,
        "BOOKING_ENV": "local",
        "BOOKING_API_KEY": SERVICE_KEY,     # the provider refuses callers without it
        "BOOKING_DATABASE_URL": os.getenv("TEST_BOOKING_DATABASE_URL", "postgresql+psycopg://booking_app:booking_app@localhost:5432/seatall_test"),
        "BOOKING_ADMIN_DATABASE_URL": os.getenv("TEST_BOOKING_ADMIN_DATABASE_URL", "postgresql+psycopg://seatall:seatall@localhost:5432/seatall_test"),
    }


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_provider(port: int | None = None):
    """Migrate the test booking schema and start the service; returns (process, url)."""
    py = PROVIDER_DIR / ".venv" / "bin" / "python"
    if not py.exists():
        pytest.skip("demo provider venv missing — run `make booking` once")
    env = provider_env()
    for step in (["-m", "scripts.setup_database"], ["-m", "alembic", "upgrade", "head"]):
        subprocess.run([str(py), *step], cwd=PROVIDER_DIR, env=env, check=True, capture_output=True)
    port = port or free_port()
    proc = subprocess.Popen([str(py), "-m", "uvicorn", "main:app", "--port", str(port)], cwd=PROVIDER_DIR, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if requests.get(url + "/health/ready", timeout=1).ok:
                return proc, url
        except requests.RequestException:
            pass
        time.sleep(0.5)
    proc.kill()
    pytest.fail("demo provider did not start")


@pytest.fixture(scope="module")
def provider(monkeypatch_module):
    proc, url = start_provider()
    assert requests.get(url + "/v1/venues", timeout=5).status_code == 401      # no key, no service
    requests.post(url + "/v1/debug/reset", headers={"X-Service-Key": SERVICE_KEY}, timeout=5).raise_for_status()
    monkeypatch_module.setenv("BOOKING_PROVIDER_URL", url)
    monkeypatch_module.setenv("BOOKING_PROVIDER_KEY", SERVICE_KEY)   # the backend's client sends it
    yield url
    proc.terminate()


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as mp:
        yield mp
