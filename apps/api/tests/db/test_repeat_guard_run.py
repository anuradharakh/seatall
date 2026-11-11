"""A turn where the model repeats the same call ends with a reply, not with the step cap's "That took more steps…".

The evals' loop: set_plan_time 8 times with the same details and the same answer, then the cap. Here a scripted model
repeats get_plan_status (same details, same answer every time): the tool runs twice, the third call is not run, the
pass ends there and the model writes one reply with no tools. No LLM.

Run with local Postgres up:  make test-db
"""

from langchain_core.messages import AIMessage, ToolMessage

from app.agents import orchestrator, runner
from scripts.seed import sid
from tests.db.test_plan_memory import ScriptedModel, call, env  # noqa: F401

BESTE = str(sid("user", "beste"))
REPLY = "Nothing new yet: the plan is waiting for votes."


def run(env, chat, script):
    model = ScriptedModel(script=list(script), seen=[])
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(model, env["saver"]))
    out = {}
    for event, payload in runner.run_agent_stream(BESTE, chat, "where are we?", "America/Chicago", persist=False):
        if event == "result":
            out = payload
    return out, model


def tool_results(model, name):
    """The tool results the model was shown in its last call."""
    return [m for m in model.seen[-1] if isinstance(m, ToolMessage) and m.name == name]


def test_an_identical_repeated_call_stops_and_the_turn_ends_with_a_reply(env):
    # the model would go on calling it; the guard leaves it 3 calls, then the reply-only call takes the next answer
    script = [call("get_plan_status") for _ in range(3)] + [AIMessage(content=REPLY)]
    out, model = run(env, "repeat-1", script)
    assert out["reply"] == REPLY and out["reply"] != runner.GAVE_UP
    shown = tool_results(model, "get_plan_status")
    assert len(shown) == 3                                           # ran, ran (marked as a repeat), not run
    assert '"repeated": true' in shown[1].content and '"not_run": true' in shown[2].content
    assert "(No new message. Write your reply" in model.seen[-1][-1].content       # the one tool-free reply
    assert len(model.seen) == 4                                      # 3 tool rounds + the reply, not 15 rounds


def test_a_turn_that_changes_its_calls_is_not_stopped(env):
    script = [call("get_plan_status"), call("recall_memory", query="dinner"), call("get_plan_status"),
              AIMessage(content=REPLY)]
    out, model = run(env, "repeat-2", script)
    assert out["reply"] == REPLY
    assert not any('"not_run": true' in m.content for m in model.seen[-1] if isinstance(m, ToolMessage))
