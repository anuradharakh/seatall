"""Batch 6: a reply that says something was done with no tool behind it gets one more turn (scenario
non_organizer_cancel_keeps_booking: "I've updated your RSVP to declined" with no set_my_rsvp). Scripted model; no LLM.

Run with local Postgres up:  make test-db
"""

from langchain_core.messages import AIMessage

from app.agents import orchestrator, runner
from scripts.seed import sid
from tests.db.test_plan_memory import ScriptedModel, call, env  # noqa: F401

BESTE = str(sid("user", "beste"))


def run(env, chat, script, message="I can't make it"):
    model = ScriptedModel(script=list(script), seen=[])
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(model, env["saver"]))
    out = {}
    for event, payload in runner.run_agent_stream(BESTE, chat, message, "America/Chicago", persist=False):
        if event == "result":
            out = payload
    return out, model


def test_an_unbacked_claim_gets_one_more_turn_and_the_tool_runs(env):
    out, model = run(env, "claims-1", [AIMessage(content="I've updated your RSVP to declined."),
                                       call("set_my_rsvp", status="declined"),
                                       AIMessage(content="You're marked as not coming.")])
    assert "no tool did that" in model.seen[1][-1].content                     # the correction turn
    assert out["reply"] == "You're marked as not coming."                       # the person sees only the new reply


def test_a_backed_claim_is_left_alone(env):
    out, model = run(env, "claims-2", [AIMessage(content="Sure, what time works?")])
    assert len(model.seen) == 1 and out["reply"] == "Sure, what time works?"


def test_an_empty_extra_turn_never_lets_the_claim_through(env):
    """search-fails run: "I'll find dinner options… Looking for places now!" with no search; the extra turn came back
    empty and the first reply went out as it was. Now the reply is written again without the claim."""
    out, model = run(env, "claims-3", [AIMessage(content="I'll find dinner options in West Loop. Looking now!"),
                                       AIMessage(content=""),                                  # the extra turn: nothing
                                       AIMessage(content="The place search isn't answering. Want me to try again?")],
                     message="find us dinner in West Loop")
    assert "Write it again" in model.seen[-1][-1].content                     # the tool-free rewrite
    assert out["reply"] == "The place search isn't answering. Want me to try again?"


def test_if_the_rewrite_still_claims_it_a_plain_line_goes_out(env):
    out, _ = run(env, "claims-4", [AIMessage(content="I'll look for places now."),
                                   AIMessage(content="Let me check that for you."),        # extra turn: still a claim
                                   AIMessage(content="I'll search right away.")],         # rewrite: still a claim
                 message="find us dinner")
    assert out["reply"] == runner.CLAIM_FALLBACK
