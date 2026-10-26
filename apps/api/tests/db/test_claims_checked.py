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
