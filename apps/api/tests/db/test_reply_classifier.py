"""S21f gate: in shadow mode a second opinion is logged next to the regex, and the regex alone decides whether the
agent runs (the agent and the shadow model are fakes; no LLM needed).

Run with local Postgres up:  make test-db
"""

import pytest

from app.agents import decisions
from app.chat import reply_classifier as rc
from app.chat.reply_classifier import Verdict
from tests.db.test_agent_chat import ALBERTO, BESTE, GROUP_CHAT, client, post, scripted_agent  # noqa: F401


class Strict:
    """A fake model that only accepts replies that look like times."""

    def classify(self, question, reply):
        return Verdict(any(ch.isdigit() for ch in reply), 0.9, "fake-model")


@pytest.fixture
def shadow_on(monkeypatch):
    monkeypatch.setattr(rc, "shadow_backend", lambda: Strict())


def _logged():
    return decisions.decisions(conversation_id=GROUP_CHAT, point="reply_classifier")


def test_a_disagreement_is_logged_and_the_regex_still_decides(client, scripted_agent, shadow_on):
    replies, calls = scripted_agent
    replies += ["Which time do you prefer?"]
    post(client, GROUP_CHAT, "@SeatAll find a table")                      # mentioned: not a shadow candidate
    assert _logged() == []

    post(client, GROUP_CHAT, "chatting with Beste about something else")   # regex: an answer; the model: no
    assert len(calls) == 2                                                  # the regex ran the agent, as before
    (d,) = _logged()
    assert d["output"] == {"regex": True, "shadow": False, "agree": False} and d["route"] == "shadow_disagree"
    assert d["model"] == "fake-model" and d["confidence"] == 0.9 and d["user_id"] == ALBERTO
    assert "Which time do you prefer?" in d["input_summary"]


def test_agreement_is_logged_and_people_nobody_asked_are_not_judged(client, scripted_agent, shadow_on):
    replies, calls = scripted_agent
    before = len(_logged())
    replies += ["What time works?"]
    post(client, GROUP_CHAT, "@SeatAll find a table")
    post(client, GROUP_CHAT, "maybe 7?", user=BESTE)                        # the agent asked Alberto, not Beste
    assert len(_logged()) == before
    post(client, GROUP_CHAT, "7pm")
    assert _logged()[-1]["route"] == "shadow_agree"


def test_with_shadow_mode_off_nothing_is_logged(client, scripted_agent, monkeypatch):
    monkeypatch.delenv("SEATALL_REPLY_CLASSIFIER", raising=False)
    replies, calls = scripted_agent
    before = len(_logged())
    replies += ["Which day?"]
    post(client, GROUP_CHAT, "@SeatAll plan something")
    post(client, GROUP_CHAT, "Saturday")
    assert len(calls) == 2 and len(_logged()) == before
