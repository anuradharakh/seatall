"""S24c: the routing label set (evals/routing_cases.jsonl) is valid and covers the hard cases (no Jev, no network)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import eval_routing  # noqa: E402

CASES = eval_routing.load_cases()


def test_every_label_is_a_real_answer_and_ids_are_unique():
    assert eval_routing.validate(CASES) == []


def test_there_are_100_plus_cases_with_the_hard_ones():
    assert len(CASES) >= 100
    tags = {t for c in CASES for t in c.get("tags", [])}
    assert {"mixed", "vague", "chatter", "tricky_names", "chicago_names", "context", "occasion", "home"} <= tags
    messages = {c["message"] for c in CASES}
    assert {"drinks after the game", "game night at mine, who's in?", "board games and wine at my place",
            "dinner at The Bowling Alley Bistro on friday"} <= messages


def test_the_restaurant_level_follows_from_the_expected_answers():
    by_msg = {c["message"]: c for c in CASES}
    assert eval_routing.expected_levels(by_msg["brunch sunday?"]) == {"full"}
    assert eval_routing.expected_levels(by_msg["bowling saturday afternoon"]) == {"search"}
    assert eval_routing.expected_levels(by_msg["game night at mine, who's in?"]) == {"none"}
    assert eval_routing.expected_levels(by_msg["dinner then a comedy show"]) == {"full"}
    assert eval_routing.expected_levels(by_msg["actually let's go bowling instead"]) == {"full"}   # a change: in flux
