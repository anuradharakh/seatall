"""Shadow reply classifier: backends, selection, and that it can never break or change a chat (no DB, no LLM)."""

import pytest

from app.chat import reply_classifier as rc


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(rc, "_backend", None)
    monkeypatch.delenv("JEV_API_KEY", raising=False)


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


def test_jev_is_a_stub_that_never_breaks_the_chat(monkeypatch):
    monkeypatch.setenv("SEATALL_REPLY_CLASSIFIER", "jev")
    assert rc.shadow_backend() is None                       # no key: shadow mode just stays off
    monkeypatch.setenv("JEV_API_KEY", "test-key")
    with pytest.raises(NotImplementedError):
        rc.JevClassifier().classify("Which time?", "7pm")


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
