import pytest


@pytest.fixture(autouse=True)
def fixed_oauth_state_secret(monkeypatch):
    """Every test signs with the same throwaway secret, so none creates a real key file in the repo."""
    from app.security import oauth_state
    monkeypatch.setenv("SEATALL_OAUTH_STATE_SECRET", "test-only-secret-not-used-anywhere-else")
    oauth_state._secret.cache_clear()
    yield
    oauth_state._secret.cache_clear()

from app.data import directory
from tests.fixtures.mock_users import GUESTS, USERS
from tests.fixtures.mock_groups import GROUPS


@pytest.fixture(scope="module")
def mock_directory():
    """Serve the scenario fixtures instead of Postgres (resolution tests need no database)."""
    with directory.override(USERS, GROUPS, GUESTS):
        yield
