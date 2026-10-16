"""P0-24: when the database is unreachable the API says so clearly and keeps answering /health."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api_without_database(monkeypatch):
    from app.db import session as db_session
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://seatall:x@127.0.0.1:5999/seatall")   # nothing listens here
    db_session.get_engine.cache_clear()
    db_session._session_factory.cache_clear()
    from main import app
    yield TestClient(app, raise_server_exceptions=False)
    db_session.get_engine.cache_clear()
    db_session._session_factory.cache_clear()


def test_a_dead_database_gives_a_clear_503_and_health_still_answers(api_without_database):
    api = api_without_database
    assert api.get("/health").json() == {"status": "ok"}                              # liveness: the process is fine
    r = api.get("/health/ready")
    assert r.status_code == 503 and "database is unavailable" in r.json()["detail"]   # readiness says what's wrong
    r = api.get("/api/me", params={"user_id": "71e55092-d781-57de-9591-628e187f72b1"})
    assert r.status_code == 503 and "try again" in r.json()["detail"].lower()
    assert api.get("/health").json() == {"status": "ok"}                              # no crash after the failures
