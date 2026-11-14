import os

import pytest

# The API reads who is calling from the session cookie. Most tests are about something else and say who they are with `user_id` in the URL,
# which the API accepts only when this is on (off by default, never on in production). It is set here, once, because module-scoped fixtures call
# the API too, before any per-test setup runs. The sign-in tests switch it off for themselves.
os.environ["SEATALL_ALLOW_USER_ID_PARAM"] = "true"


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


@pytest.fixture(autouse=True)
def no_live_yes_gate(monkeypatch, request):
    """The yes gate asks Jev about a reply the rules refused: tests never do (yes-gate tests pass a fake). The
    scenario runner (`live_agent`) keeps it, so `make eval-scenarios` measures what people get."""
    from app.chat import yes_gate
    monkeypatch.setattr(yes_gate, "_backend", None)
    if "live_agent" not in request.fixturenames:
        monkeypatch.setenv("SEATALL_YES_GATE", "off")


class _NoLiveAgent:
    def __getattr__(self, name):
        raise RuntimeError("the live agent (Gemini) is off in tests: swap in a scripted model or fake run_agent_stream")


@pytest.fixture(autouse=True)
def no_live_agent(monkeypatch, request):
    """The real agent calls Gemini, and its memory is bound to the DATABASE_URL of its first import (the dev
    database in a full run). Tests never use it: a chat message that reaches it gets the "Sorry" reply. Agent
    tests swap in a scripted model (`runner.agent`) or fake `run_agent_stream`. The one exception is the scenario
    runner (`make eval-scenarios`, the `live_agent` fixture): it asks for the real agent on the test database."""
    if "live_agent" in request.fixturenames:
        return
    import sys
    runner = sys.modules.get("app.agents.runner")      # importing it here would build the real agent
    if runner is not None:
        monkeypatch.setattr(runner, "agent", _NoLiveAgent())


from app.data import directory
from tests.fixtures.mock_users import GUESTS, USERS
from tests.fixtures.mock_groups import GROUPS


@pytest.fixture(scope="module")
def mock_directory():
    """Serve the scenario fixtures instead of Postgres (resolution tests need no database)."""
    with directory.override(USERS, GROUPS, GUESTS):
        yield
