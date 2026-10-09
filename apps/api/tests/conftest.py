import pytest

from app.data import directory
from tests.fixtures.mock_users import GUESTS, USERS
from tests.fixtures.mock_groups import GROUPS


@pytest.fixture(scope="module")
def mock_directory():
    """Serve the scenario fixtures instead of Postgres (resolution tests need no database)."""
    with directory.override(USERS, GROUPS, GUESTS):
        yield
