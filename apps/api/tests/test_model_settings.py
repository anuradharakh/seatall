"""The chat model's settings (app/agents/model.py): the reasoning level and the text of a reply."""

import pytest

from app.agents import model


def test_thinking_is_low_unless_set(monkeypatch):
    monkeypatch.delenv("GEMINI_THINKING", raising=False)
    assert model.thinking_level() == "low"


@pytest.mark.parametrize("value, level", [("medium", "medium"), ("HIGH", "high"), (" low ", "low"), ("default", None)])
def test_thinking_level_from_env(monkeypatch, value, level):
    monkeypatch.setenv("GEMINI_THINKING", value)
    assert model.thinking_level() == level


def test_unknown_thinking_level_is_refused(monkeypatch):
    monkeypatch.setenv("GEMINI_THINKING", "max")
    with pytest.raises(ValueError):
        model.thinking_level()


def test_the_level_reaches_the_request_and_signatures_survive(monkeypatch):
    """The v1 request carries thinking_level, and a tool call's thought signature is kept (LangChain's v1 request
    drops it, and Gemini then refuses the next call)."""
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    monkeypatch.setenv("GEMINI_THINKING", "low")
    monkeypatch.setenv("GCP_PROJECT_ID", "test-project")
    llm = model.build_llm()
    call = {"name": "scout_venues", "args": {"cuisine": "thai"}, "id": "c1"}
    history = [HumanMessage("Thai on Friday"),
               AIMessage("", tool_calls=[call], additional_kwargs={
                   "__gemini_function_call_thought_signatures__": {"c1": "c2lnbmF0dXJl"}}),
               ToolMessage("Thai Spice", tool_call_id="c1", name="scout_venues")]
    request = llm._prepare_request_gemini(history)
    assert request.generation_config.thinking_config.thinking_level.name == "LOW"
    calls = [p for c in request.contents for p in c.parts if p.function_call.name]
    assert calls and calls[0].thought_signature == b"signature"


def test_text_of_reads_content_parts():
    from langchain_core.messages import AIMessage
    assert model.text_of(AIMessage(content=[{"type": "text", "text": "Hi"}, {"type": "thinking", "thinking": "x"}])) == "Hi"
    assert model.text_of(AIMessage(content="plain")) == "plain"
