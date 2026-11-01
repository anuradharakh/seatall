"""S24b2: every agent run logs what it cost (Gemini's own token counts), the "before" number for per-outing
instructions and tools (scripted model, no LLM).

Run with local Postgres up:  make test-db
"""

from langchain_core.messages import AIMessage

from app.agents import decisions, orchestrator, runner
from scripts.seed import sid
from tests.db.test_plan_memory import ScriptedModel, call, env  # noqa: F401

BESTE = str(sid("user", "beste"))


def counted(msg: AIMessage, inp: int, out: int, thinking: int = 0, cached: int = 0) -> AIMessage:
    """Counts shaped like Gemini's (thinking tokens only in the details and the total)."""
    msg.usage_metadata = {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out + thinking,
                          "input_token_details": {"cache_read": cached}, "output_token_details": {"reasoning": thinking}}
    return msg


def run(env, chat, script, message="drinks tonight?"):
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(ScriptedModel(script=list(script), seen=[]), env["saver"]))
    for _ in runner.run_agent_stream(BESTE, chat, message, "America/Chicago", persist=False):
        pass
    return decisions.decisions(conversation_id=chat, point="usage")


def test_a_run_logs_its_model_calls_and_tokens(env):
    rows = run(env, "chat_usage_1", [counted(call("set_plan_budget", tier=2), 9000, 40, thinking=300),
                                     counted(AIMessage(content="Keeping it moderate."), 9400, 25, thinking=100, cached=8000)])
    (row,) = rows
    out = row["output"]
    assert (out["model_calls"], out["counted_calls"], out["input_tokens"], out["output_tokens"]) == (2, 2, 18400, 65)
    assert (out["thinking_tokens"], out["cached_input_tokens"], out["total_tokens"]) == (400, 8000, 18865)
    assert out["routing_mode"] == "off" and out["sections"] == []
    assert row["route"] == "done" and row["latency_ms"] is not None and row["input_summary"] == "drinks tonight?"


def test_a_model_without_counts_is_logged_but_not_counted(env):
    (row,) = run(env, "chat_usage_2", [AIMessage(content="Hi!")])
    assert (row["output"]["model_calls"], row["output"]["counted_calls"], row["output"]["input_tokens"]) == (1, 0, 0)
