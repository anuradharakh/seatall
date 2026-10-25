"""Batch 6: what a reply claims, checked against the tools that ran (pure, no LLM)."""

from app.agents import claims


def test_a_claim_with_no_tool_behind_it_is_found():
    assert [w for w, _ in claims.unbacked("I've updated your RSVP to declined.", set())] == ["an RSVP"]
    assert claims.unbacked("I've updated your RSVP to declined.", {"set_my_rsvp"}) == []
    assert [w for w, _ in claims.unbacked("I'll look for an indoor option.", {"check_weather"})] == []   # a check ran
    assert [w for w, _ in claims.unbacked("I'll look for an indoor option.", set())] == ["a search it promised"]
    assert claims.unbacked("Only Anu can cancel it; want me to let her know?", set()) == []


def test_the_correction_quotes_what_was_said():
    text = claims.correction([("an RSVP", "updated your RSVP to declined")])
    assert '"updated your RSVP to declined"' in text and "no tool did that" in text
