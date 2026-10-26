"""Audit H5: a run that ends with no words never shows a tool's message (written for the model: "Read this back to
the organizer…") as the reply. The model writes one in a reply-only call; a neutral line if even that fails. No LLM.

Run with local Postgres up:  make test-db
"""

from langchain_core.messages import AIMessage

from app.agents import orchestrator, runner
from scripts.seed import sid
from tests.db.test_plan_memory import ScriptedModel, call, env  # noqa: F401

BESTE = str(sid("user", "beste"))


def run(env, chat, script):
    model = ScriptedModel(script=list(script), seen=[])
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(model, env["saver"]))
    out = {}
    for event, payload in runner.run_agent_stream(BESTE, chat, "dinner with Anu", "America/Chicago", persist=False):
        if event == "result":
            out = payload
    return out, model


def test_a_silent_ending_gets_the_models_own_reply_never_a_tools_message(env):
    out, model = run(env, "silent-1", [call("resolve_participants", person_names=["Anu"]), AIMessage(content=""),
                                       AIMessage(content="Anu's in. When suits you both?")])
    assert out["reply"].endswith("Anu's in. When suits you both?")                 # (after the code's invite line)
    assert "(No new message. Write your reply" in model.seen[-1][-1].content       # the reply-only call
    assert "carry on with the plan" not in out["reply"] and "SeatAll tells" not in out["reply"]


def test_if_even_that_fails_the_reply_is_neutral(env):
    out, _ = run(env, "silent-2", [call("resolve_participants", person_names=["Anu"]), AIMessage(content="")])
    assert out["reply"].endswith("Done.")                                           # (after the code's invite line)
