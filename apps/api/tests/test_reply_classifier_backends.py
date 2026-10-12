"""Shadow reply classifier: backends, selection, and that it can never break or change a chat (no DB, no LLM)."""

import pytest

from app.chat import reply_classifier as rc


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(rc, "_backend", None)
    monkeypatch.delenv("JEV_API", raising=False)


def test_the_regex_backend_is_todays_rule():
    regex = rc.RegexClassifier()
    assert regex.classify("What's your phone number?", "402-999-9999").answers is True
    assert regex.classify("Booked! See you Friday.", "great").answers is False
    assert regex.classify("Which time?", "x" * (rc.MAX_ANSWER_CHARS + 1)).answers is False


def test_shadow_mode_is_off_unless_switched_on(monkeypatch):
    monkeypatch.delenv("SEATALL_REPLY_CLASSIFIER", raising=False)
    assert rc.shadow_backend() is None
    monkeypatch.setenv("SEATALL_REPLY_CLASSIFIER", "something-else")
    assert rc.shadow_backend() is None
    monkeypatch.setenv("SEATALL_REPLY_CLASSIFIER", "regex")
    assert isinstance(rc.shadow_backend(), rc.RegexClassifier)


def test_jev_without_a_key_never_breaks_the_chat(monkeypatch):
    monkeypatch.setenv("SEATALL_REPLY_CLASSIFIER", "jev")
    assert rc.shadow_backend() is None                       # no key: shadow mode just stays off


def test_jev_turns_its_probability_into_a_verdict(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv("JEV_API", "test-key")
    jev = rc.JevClassifier()
    sent = []

    def fake_system_one(state, questions):
        sent.append(state)
        p = 0.98 if state["person_replied"] == "8 works" else 0.03
        return SimpleNamespace(model="jev-1.13.0", answers={"answers": SimpleNamespace(noul=p)})
    monkeypatch.setattr(jev._client, "system_one", fake_system_one)

    yes = jev.classify("Which time, 6:30 or 8?", "8 works")
    no = jev.classify("Which time, 6:30 or 8?", "chatting about something else")
    assert (yes.answers, yes.confidence, yes.model) == (True, 0.98, "jev-1.13.0")
    assert (no.answers, no.confidence) == (False, 0.97)
    assert sent[0] == {"seatall_said": "Which time, 6:30 or 8?", "person_replied": "8 works"}


def test_a_failing_backend_is_logged_and_swallowed(monkeypatch):
    monkeypatch.setattr(rc, "question_to", lambda *_: "Which time do you prefer?")
    logged = []
    monkeypatch.setattr(rc.decisions, "log_decision", lambda *a, **k: logged.append(k))

    class Broken:
        def classify(self, question, reply):
            raise RuntimeError("model down")
    assert rc.shadow("c", "u", 5, "7pm", True, backend=Broken()) is None
    assert logged == []


def test_a_message_nobody_was_waiting_for_is_not_judged(monkeypatch):
    monkeypatch.setattr(rc, "question_to", lambda *_: None)

    class Never:
        def classify(self, question, reply):
            raise AssertionError("should not be asked")
    assert rc.shadow("c", "u", 5, "hello", False, backend=Never()) is None
