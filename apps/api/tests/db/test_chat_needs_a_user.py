"""A3: /chat and /chat/stream need a real SeatAll user; there is no "user_001" fallback any more (no agent runs)."""

import pytest
from fastapi.testclient import TestClient

from app.agents.context import current_ids


@pytest.fixture
def client(seeded):
    return TestClient(__import__("main").app)


@pytest.mark.parametrize("path", ["/chat", "/chat/stream"])
def test_no_user_or_an_unknown_one_is_refused_before_the_agent_runs(client, monkeypatch, path):
    from app.agents import runner
    monkeypatch.setattr(runner, "run_agent", lambda *a, **k: pytest.fail("the agent ran"))
    monkeypatch.setattr(runner, "run_agent_stream", lambda *a, **k: pytest.fail("the agent ran"))
    assert client.post(path, json={"group_id": "x", "message": "hi"}).status_code == 422
    r = client.post(path, json={"group_id": "x", "user_id": "user_001", "message": "hi"})
    assert r.status_code == 400 and "Unknown user" in r.json()["detail"]


def test_the_agent_context_has_no_made_up_person():
    assert current_ids({"configurable": {"thread_id": "t"}}) == ("", "t")
