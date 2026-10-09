# app/agents/orchestrator.py
# The ReAct orchestrator: a Gemini model that reasons and calls the SeatAll tools
# in a loop until the plan is done. This REPLACES the fixed node pipeline in
# graph.py — the model now decides which tool to use and when (the agentic part),
# while the tools stay deterministic (the reliable part) and book_reservation
# stays guarded (the safe part).

import os

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.prebuilt import create_react_agent

from app.agents.context import current_timezones
from app.agents.tools import ALL_TOOLS
from app.agents.prompt import build_system_prompt
from app.persistence.checkpoint import make_checkpointer


def _build_llm():
    return init_chat_model(
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        model_provider="google_vertexai",
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION", "us-central1"),
        temperature=0.3,  # a little warmth in the conversation; tools are deterministic
    )


def _has_text(msg) -> bool:
    content = msg.content
    if isinstance(content, str):
        return bool(content.strip())
    return any(isinstance(p, dict) and (p.get("text") or "").strip() for p in content or [])


def clean_history(messages: list) -> list:
    """Drop assistant messages with no text and no tool call.

    Gemini sometimes ends a turn right after a tool call with an empty message. Saved in the
    conversation, it makes every later request fail ("must include at least one parts field"),
    so it never goes back to the model — which also repairs threads that already have one.
    """
    return [m for m in messages if not (isinstance(m, AIMessage) and not m.tool_calls and not _has_text(m))]


def _prompt(state, config: RunnableConfig = None):
    """Build the system prompt fresh for every turn.

    It has to be a callable, not a constant: the prompt states today's date and
    the user's time zone, and both are per-request. As a module-level f-string the
    date was frozen at import, so a server left running overnight kept telling the
    model it was still yesterday. LangGraph passes `config` because it's annotated
    as RunnableConfig, which is how the injected time zones reach us.
    """
    user_tz, venue_tz = current_timezones(config)
    messages = state.get("messages", []) if isinstance(state, dict) else getattr(state, "messages", [])
    return [SystemMessage(content=build_system_prompt(user_tz, venue_tz))] + clean_history(list(messages))


agent = create_react_agent(
    _build_llm(),
    tools=ALL_TOOLS,
    prompt=_prompt,
    checkpointer=make_checkpointer(),  # Postgres: survives restarts, shared across instances
)
