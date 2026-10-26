"""S24b2 step 3: live routing's restaurant level decides the tools. At someone's home the model is bound without the
4 restaurant tools; for an outing out of the house that is not food (a show, bowling) only the table check and
booking go, so it can still find places; otherwise nothing changes. The prompt never describes a tool that isn't
bound (scripted model and a fake Jev; no LLM, no network).

Run with local Postgres up:  make test-db
"""

from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.agents import decisions, orchestrator, routing, runner
from app.agents.tools import ALL_TOOLS, RESTAURANT_TOOLS, TABLE_TOOLS
from scripts.seed import sid
from tests.db.test_plan_memory import ScriptedModel, env  # noqa: F401
from tests.db.test_routing import FakeJev

BESTE = str(sid("user", "beste"))


class RecordingModel(ScriptedModel):
    """A scripted model that remembers which tools it was bound to."""
    bound: list[Any] = []

    def bind_tools(self, tools, **kwargs):
        self.bound.append([t.name for t in tools])
        return self


@pytest.fixture
def jev(env, monkeypatch):
    fake = FakeJev()
    monkeypatch.setattr(routing, "_jev", lambda: fake)
    return fake


def run(env, chat, message, mode, monkeypatch):
    monkeypatch.setenv("SEATALL_ROUTING", mode)
    model = RecordingModel(script=[AIMessage(content="On it.")], seen=[], bound=[])
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(model, env["saver"]))
    for _ in runner.run_agent_stream(BESTE, chat, message, "America/Chicago", persist=False):
        pass
    (row,) = decisions.decisions(conversation_id=chat, point="usage")
    return model, row["output"]


def _prompt_text(model) -> str:
    return model.seen[0][0].content           # the system message of the first model call


def test_a_potluck_at_home_gets_no_restaurant_tools_and_no_restaurant_flow(env, jev, monkeypatch):
    model, usage = run(env, "chat_tools_1", "potluck at mine saturday", "on", monkeypatch)
    assert model.bound and not set(RESTAURANT_TOOLS) & set(model.bound[-1])
    assert len(model.bound[-1]) == len(ALL_TOOLS) - len(RESTAURANT_TOOLS) and "resolve_participants" in model.bound[-1]
    text = _prompt_text(model)
    from app.agents import prompt
    described = text.replace(prompt._part("rules.md"), "")                          # rules.md: "booked=true", not a description
    assert not any(name in described for name in RESTAURANT_TOOLS)                  # nothing describes them
    assert "# Hangouts" in text and "Where: at someone's home" in text
    assert (usage["tools"], usage["restaurants"], usage["routing_mode"]) == (len(ALL_TOOLS) - len(RESTAURANT_TOOLS), "none", "on")


def test_bowling_can_still_find_places_but_not_book_a_table(env, jev, monkeypatch):
    model, usage = run(env, "chat_tools_3", "bowling saturday?", "on", monkeypatch)
    assert {"search_places", "rank_venues"} <= set(model.bound[-1])
    assert not set(TABLE_TOOLS) & set(model.bound[-1])                    # incl. the scout: it checks tables
    text = _prompt_text(model)
    assert "# Finding a place" in text and "# Places with a table, and booking" not in text
    assert (usage["tools"], usage["restaurants"]) == (len(ALL_TOOLS) - len(TABLE_TOOLS), "search")


def test_brunch_keeps_every_tool(env, jev, monkeypatch):
    model, usage = run(env, "chat_tools_2", "brunch sunday?", "on", monkeypatch)
    assert model.bound[-1] == [t.name for t in ALL_TOOLS] and usage["tools"] == len(ALL_TOOLS)
    assert "# Places with a table, and booking" in _prompt_text(model)


@pytest.mark.parametrize("mode", ["shadow", "off"])
def test_shadow_and_off_never_change_the_tools(env, jev, monkeypatch, mode):
    model, usage = run(env, f"chat_tools_{mode}", "potluck at mine saturday", mode, monkeypatch)
    assert model.bound[-1] == [t.name for t in ALL_TOOLS] and usage["tools"] == len(ALL_TOOLS)
    assert "# Places with a table, and booking" in _prompt_text(model)
