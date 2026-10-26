# app/agents/orchestrator.py
# The ReAct orchestrator: a Gemini model that reasons and calls the SeatAll tools
# in a loop until the plan is done. This REPLACES the fixed node pipeline in
# graph.py — the model now decides which tool to use and when (the agentic part),
# while the tools stay deterministic (the reliable part) and book_reservation
# stays guarded (the safe part).

import os

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, SystemMessage, trim_messages
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_config
from langgraph.prebuilt import create_react_agent

from app.agents import plan_context
from app.agents.context import current_ids, current_plan_ref, current_timezones, run_state, save_routing_occasion
from app.agents.tools import ALL_TOOLS, tools_for
from app.agents.prompt import build_system_prompt
from app.persistence.checkpoint import get_checkpointer


def _build_llm():
    return init_chat_model(
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        model_provider="google_vertexai",
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION", "us-central1"),
        temperature=0.3,  # a little warmth in the conversation; tools are deterministic
        # a Gemini call that never answers used to hang the run (and the person's message) for hours: give up after
        # this long and retry twice; a run that still fails ends with "Sorry, I couldn't finish that"
        timeout=float(os.getenv("SEATALL_LLM_TIMEOUT_SECONDS", "60")),
        max_retries=int(os.getenv("SEATALL_LLM_RETRIES", "2")),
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


CONTEXT_MESSAGES = int(os.getenv("SEATALL_CONTEXT_MESSAGES", "24"))


def trim(messages: list) -> list:
    """Keep only the most recent messages (starting on a person's message, never splitting a tool call
    from its result). Facts that must survive come from the database block, not from old turns."""
    return trim_messages(messages, max_tokens=CONTEXT_MESSAGES, token_counter=len, strategy="last",
                         start_on="human", include_system=False, allow_partial=False)


def _said_when(message: str | None, user_tz: str) -> str | None:
    """The day AND time the person gave in this message, worked out in code ("Sat Oct 24, evening"), or None: both
    are needed (a day alone, or "next Friday" when it's ambiguous, is not a time to save)."""
    from app.agents.tools import said_a_time
    from app.services import clock
    from app.services.time_text import _resolve, to_clock
    if not message or not said_a_time({"user_message": message}):
        return None
    kind, day, _, _ = _resolve(message, clock.today_in(user_tz), clock.now_in(user_tz).strftime("%H:%M"))
    if kind != "date":
        return None
    import re
    clock_time = re.search(r"\b\d{1,2}(:\d{2})?\s*(am|pm)\b|\bat \d{1,2}(:\d{2})?\b", message, re.I)   # "8pm" wins
    named = re.search(r"\b(noon|midnight|breakfast|brunch|lunch|dinner|supper|morning|afternoon|evening|tonight|night)\b",
                      message, re.I)
    time = (clock_time or named).group(0) if (clock_time or named) else (to_clock(message) or "")
    return f"{day:%a %b} {day.day}, {time}".rstrip(", ")


def _prompt(state, config: RunnableConfig = None):
    """Build the system prompt fresh for every model call.

    It has to be a callable, not a constant: it states today's date, the user's time zone and the
    plan's current state, all per-request (and the plan can change between two steps of one run:
    a tool creates it, ranks venues, records a vote). LangGraph passes `config` because it's annotated
    as RunnableConfig, which is how the injected ids and time zones reach us.
    """
    user_tz, venue_tz = current_timezones(config)
    user_id, chat_id = current_ids(config)
    messages = state.get("messages", []) if isinstance(state, dict) else getattr(state, "messages", [])
    save_routing_occasion(run_state(config))            # a plan made by the last tool call gets routing's occasion
    routing = run_state(config).get("routing")          # live routing mode only (S24b); None otherwise
    block = plan_context.build(chat_id, current_plan_ref(config), user_id, routing,
                               at_home=bool(run_state(config).get("at_home")),          # said by resolve_participants
                               said_when=_said_when(run_state(config).get("user_message"), user_tz))
    said = run_state(config).get("user_message")       # the person's own words this turn (their day, worked out in code)
    return [SystemMessage(content=build_system_prompt(user_tz, venue_tz, block, routing, said))] + trim(clean_history(list(messages)))


def build_agent(llm, checkpointer):
    """The ReAct agent. The model is chosen per call so it can be bound to only the tools this run needs (S24b2:
    live routing may leave the 4 restaurant tools out, see tools_for); every tool stays registered to run."""
    bound = {}

    def model(state, runtime):
        tools = tools_for(run_state(get_config()).get("routing"))
        key = tuple(t.name for t in tools)
        if key not in bound:
            bound[key] = llm.bind_tools(tools)
        return bound[key]

    graph = create_react_agent(model, tools=ALL_TOOLS, prompt=_prompt, checkpointer=checkpointer)
    graph.seatall_llm = llm               # for one reply-only call when a run ends with no words (runner._write_reply)
    return graph


agent = build_agent(_build_llm(), get_checkpointer())  # Postgres memory: survives restarts, shared across instances
