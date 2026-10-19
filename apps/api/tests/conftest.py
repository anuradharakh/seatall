import pytest


@pytest.fixture(autouse=True)
def fixed_oauth_state_secret(monkeypatch):
    """Every test signs with the same throwaway secret, so none creates a real key file in the repo."""
    from app.security import oauth_state
    monkeypatch.setenv("SEATALL_OAUTH_STATE_SECRET", "test-only-secret-not-used-anywhere-else")
    oauth_state._secret.cache_clear()
    yield
    oauth_state._secret.cache_clear()

@pytest.fixture(autouse=True)
def no_live_speak_gate(monkeypatch):
    """The speak gate calls Jev (a hosted model) when a key is in .env: tests never do. Gate tests pass a fake."""
    from app.chat import gate
    monkeypatch.setenv("SEATALL_GATE", "off")
    monkeypatch.setattr(gate, "_backend", None)
    monkeypatch.setenv("SEATALL_ROUTING", "off")         # S24b: no background Jev call in tests; routing tests opt in


from app.data import directory
from tests.fixtures.mock_users import GUESTS, USERS
from tests.fixtures.mock_groups import GROUPS


@pytest.fixture(scope="module")
def mock_directory():
    """Serve the scenario fixtures instead of Postgres (resolution tests need no database)."""
    with directory.override(USERS, GROUPS, GUESTS):
        yield
