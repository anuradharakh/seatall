"""Only a short, unqualified yes counts as consent. Doubts, conditions, questions and new details do not."""

import pytest

from app.persistence.confirmations import is_affirmative

YES = ["yes", "Yes!", "yes, cancel it", "ok", "okay, go ahead", "Yes please book it", "confirm", "I confirm", "sure",
       "do it", "[Minhae · 71e55092] yes", "yes that works", "Yeah sounds good", "absolutely", "YES", "yep, book it", "Approved"]
NO = ["no", "nope", "not sure", "I'm not sure", "yes but make it 8pm", "yes, actually change it to Sunday", "yes?",
      "can you confirm the time?", "", None, "maybe", "wait", "hold on", "don't book it", "I'd like to think about it",
      "book a different one", "cancel that", "thanks", "ok but cheaper", "yes " + "and then some more words " * 4,
      "let me ask the others first", "what's the fee?", "no, not yet", "never mind", "hmm",
      # a yes wrapped in chatter or extra details is not an approval
      "lol ok thanks", "ok thanks", "ok thanks bye", "sure whatever", "ok cool see you there", "yes and tell Beste",
      "okay I guess", "yes book the second one", "haha yes"]


@pytest.mark.parametrize("text", YES)
def test_a_clear_yes_counts(text):
    assert is_affirmative(text) is True


@pytest.mark.parametrize("text", NO)
def test_anything_else_does_not(text):
    assert is_affirmative(text) is False
