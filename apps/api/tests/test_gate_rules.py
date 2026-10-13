"""The speak gate's rules: chatter never reaches Jev, the threshold decides, failures stay quiet (no DB, no Jev)."""

import pytest

from app.chat import gate


class FakeJev:
    def __init__(self, p=0.0, fail=False):
        self.p, self.fail, self.asked = p, fail, []

    def noul(self, state, instructions):
        self.asked.append(state)
        if self.fail:
            raise TimeoutError("Jev did not answer")
        return self.p, "jev-test"


@pytest.fixture(autouse=True)
def no_db_logging(monkeypatch):
    monkeypatch.setattr(gate.decisions, "log_decision", lambda *a, **k: None)


@pytest.mark.parametrize("text", ["ok", "lol", "haha", "Thanks!", "👍", "sounds good", "hi", "  ", "🍻🍻"])
def test_pure_chatter_never_asks_jev(text):
    jev = FakeJev(p=1.0)
    d = gate.decide("c", "u", None, text, backend=jev)
    assert (d.run, d.reason, jev.asked) == (False, "chatter", [])


@pytest.mark.parametrize("text", ["recommend us something", "what do we have as an option", "hi anu how are you?"])
def test_real_messages_go_to_jev(text):
    assert not gate.is_chatter(text)


def test_only_a_confident_yes_makes_seatall_speak(monkeypatch):
    assert gate.decide("c", "u", None, "recommend us something", backend=FakeJev(p=0.96)).run is True
    assert gate.decide("c", "u", None, "which place do you have in mind", backend=FakeJev(p=0.37)).run is False  # quiet
    monkeypatch.setenv("SEATALL_GATE_THRESHOLD", "0.3")
    assert gate.decide("c", "u", None, "which place do you have in mind", backend=FakeJev(p=0.37)).run is True


def test_jev_failing_or_switched_off_means_quiet(monkeypatch):
    d = gate.decide("c", "u", None, "recommend us something", backend=FakeJev(fail=True))
    assert (d.run, d.reason) == (False, "unavailable")
    monkeypatch.setenv("SEATALL_GATE", "off")
    assert gate.decide("c", "u", None, "recommend us something").reason == "off"


def test_jev_is_asked_about_the_message_with_its_chat_context():
    jev = FakeJev(p=0.9)
    gate.decide("c", "u", None, "what do we have as an option", backend=jev)
    assert jev.asked[0]["message"] == "what do we have as an option"
    assert set(jev.asked[0]) == {"message", "recent_chat", "seatall_last_said"}
