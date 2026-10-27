"""The Jev yes check sits behind the rules: hard no's never reach it, and without Jev nothing changes."""

import pytest

from app.agents import decisions
from app.chat import yes_gate

SUMMARY = "Book Alpha on Fri Oct 30 at 7:00 PM for 4."


class FakeJev:
    def __init__(self, p=0.95, fail=False):
        self.p, self.fail, self.asked = p, fail, []

    def noul(self, state, instructions):
        self.asked.append(state)
        if self.fail:
            raise TimeoutError("jev down")
        return self.p, "jev-fake"


@pytest.fixture(autouse=True)
def no_decision_log(monkeypatch):
    logged = []
    monkeypatch.setattr(decisions, "log_decision", lambda point, **kw: logged.append((point, kw)))
    return logged


@pytest.mark.parametrize("text", ["perfect, the 7pm one", "yes please, book Alpha", "yes that's the one",
                                  "perfect", "love it, book Alpha", "great choice"])
def test_a_reply_the_rules_refuse_can_go_to_jev(text):
    assert yes_gate.could_be_yes(text) is True


@pytest.mark.parametrize("text", [
    "lol ok thanks", "ok thanks", "okay I guess", "maybe", "hmm", "haha yes", "yes but make it 8pm",
    "book the other one instead", "wait", "not yet", "can we do 8?", "let me ask the others first",
    "yes if it's under $50", "I think so", "👍", "", None, "yes " + "and more words " * 8])
def test_hard_rules_say_no_before_any_model(text):
    jev = FakeJev(p=1.0)
    assert yes_gate.could_be_yes(text) is False
    assert yes_gate.agrees(text, SUMMARY, backend=jev) is False and jev.asked == []


def test_jev_decides_the_rest_with_the_summary_and_a_high_bar(monkeypatch, no_decision_log):
    sure, unsure = FakeJev(p=0.9), FakeJev(p=0.8)
    assert yes_gate.agrees("perfect, the 7pm one", SUMMARY, backend=sure) is True
    assert sure.asked == [{"seatall_asked": SUMMARY, "person_replied": "perfect, the 7pm one"}]
    assert yes_gate.agrees("perfect, the 7pm one", SUMMARY, backend=unsure) is False     # 0.8 < 0.85
    assert [(p, kw["route"]) for p, kw in no_decision_log] == [("yes_gate", "yes"), ("yes_gate", "no")]
    monkeypatch.setenv("SEATALL_YES_THRESHOLD", "0.75")
    assert yes_gate.agrees("perfect, the 7pm one", SUMMARY, backend=unsure) is True


def test_no_jev_or_a_failing_jev_means_only_a_plain_yes_confirms(monkeypatch):
    assert yes_gate.agrees("perfect", SUMMARY, backend=FakeJev(fail=True)) is False
    monkeypatch.setenv("SEATALL_YES_GATE", "off")
    assert yes_gate._jev() is None and yes_gate.agrees("perfect", SUMMARY) is False
    monkeypatch.setenv("SEATALL_YES_GATE", "jev")
    monkeypatch.delenv("JEV_API", raising=False)
    assert yes_gate._jev() is None
