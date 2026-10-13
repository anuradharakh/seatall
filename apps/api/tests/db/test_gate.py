"""S23a gate: in group and plan chats an untagged message runs SeatAll only when Jev says it was meant for it
(the agent and Jev are fakes; no LLM, no network).

Replays the report: in a shared plan chat, "recommend us something" got no answer until @seatall was added.
Run with local Postgres up:  make test-db
"""

import pytest

from app.agents import decisions
from app.chat import gate
from tests.db.test_agent_chat import ALBERTO, ASSISTANT, BESTE, GROUP_CHAT, client, post, scripted_agent  # noqa: F401

FOR_SEATALL = {"recommend us something", "what do we have as an option", "any vegan places around here?"}


class FakeJev:
    """Yes (0.95) for requests to SeatAll, no (0.05) for friends talking; remembers what it was shown."""

    def __init__(self):
        self.asked = []

    def noul(self, state, instructions):
        self.asked.append(state)
        return (0.95 if state["message"] in FOR_SEATALL else 0.05), "jev-test"


@pytest.fixture
def jev(monkeypatch):
    fake = FakeJev()
    monkeypatch.setattr(gate, "_jev", lambda: fake)
    return fake


def _gate_log():
    return [(d["input_summary"], d["route"], d["output"]["reason"]) for d in decisions.decisions(point="gate")]


def test_a_request_to_seatall_without_the_tag_gets_an_answer(client, scripted_agent, jev):
    replies, calls = scripted_agent
    replies += ["Here are three spots."]
    post(client, GROUP_CHAT, "hi beste how are you?")                   # friends talking: SeatAll stays quiet
    assert calls == []
    post(client, GROUP_CHAT, "recommend us something")                  # meant for SeatAll, no tag
    assert [c["message"] for c in calls] == ["recommend us something"]
    assert ("hi beste how are you?", "skip", "jev") in _gate_log()
    assert ("recommend us something", "run", "jev") in _gate_log()


def test_chatter_never_reaches_jev_and_the_tag_needs_no_gate(client, scripted_agent, jev):
    replies, calls = scripted_agent
    before = len(jev.asked)
    post(client, GROUP_CHAT, "lol")
    assert calls == [] and len(jev.asked) == before                     # no model call for a "lol"
    post(client, GROUP_CHAT, "@SeatAll find drinks")
    assert len(calls) == 1 and len(jev.asked) == before                 # tagged: runs without asking Jev


def test_jev_sees_the_recent_chat_by_name_and_what_seatall_last_said(client, scripted_agent, jev):
    replies, calls = scripted_agent
    replies += ["Want me to look for drinks?"]
    post(client, GROUP_CHAT, "@SeatAll hi")
    post(client, GROUP_CHAT, "any vegan places around here?", user=BESTE)    # Beste wasn't asked: the gate decides
    seen = jev.asked[-1]
    assert seen["message"] == "any vegan places around here?"
    assert seen["seatall_last_said"] == "Want me to look for drinks?"
    assert any(line.startswith("Alberto: ") for line in seen["recent_chat"])
    assert not any("-" in line.split(":")[0] for line in seen["recent_chat"])   # names, not ids
    assert calls[-1]["message"] == "any vegan places around here?"


def test_private_chats_never_use_the_gate(client, scripted_agent, jev):
    replies, calls = scripted_agent
    before = len(jev.asked)
    post(client, ASSISTANT, "hi anu how are you?")                     # a 1:1 chat with SeatAll: it always answers
    assert len(calls) == 1 and len(jev.asked) == before
