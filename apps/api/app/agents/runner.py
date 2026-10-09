# app/agents/runner.py
# Drives the ReAct orchestrator for the HTTP layer and translates its live tool
# activity into the same {step}/{result} shape the frontend already consumes. Each
# tool the agent calls becomes a real "thinking" step (not hand-authored filler),
# and the venue cards are pulled from the search/rank tool outputs.

import json
import os

from langgraph.errors import GraphRecursionError

from app.agents.orchestrator import agent
from app.data.directory import USERS
from app.persistence.messages import save_message
from app.services.resolution import group_for_chat


# Bounded cost: a turn may call at most this many tools (each costs ~2 graph steps).
MAX_TOOL_CALLS = int(os.getenv("SEATALL_MAX_TOOL_CALLS", "8"))
GAVE_UP = "That took more steps than I'm allowed in one go — tell me what to focus on and I'll continue."


def _tag_sender(user_id: str, chat_id: str, message: str, shared: bool = False) -> str:
    """In a shared group chat, prefix each message with its sender so the agent knows
    WHO said "I'm vegan this week". Private chats are left untouched."""
    if not (shared or group_for_chat(chat_id)):
        return message
    u = USERS.get(user_id) or {}
    label = u.get("name", user_id) + (f" {u['last_name'][0]}." if u.get("last_name") else "")
    return f"[{label} · {user_id}] {message}"


def _msg_text(msg) -> str:
    """Extract plain text from a message whose content may be a string or a list
    of Gemini content parts."""
    c = getattr(msg, "content", "")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(
            p.get("text", "") for p in c
            if isinstance(p, dict) and p.get("type") == "text"
        )
    return str(c or "")


def _parse_tool_result(msg):
    """A ToolMessage's content is the JSON-serialized dict the tool returned."""
    raw = getattr(msg, "content", None)
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return {}


def _step_for_tool(name: str, result: dict) -> str | None:
    """Human-readable step from a tool result (mirrors the old per-node steps)."""
    if name == "resolve_participants":
        if result.get("resolved"):
            return f"Resolved {result.get('group_name')} ({result.get('member_count')} members)"
        return None  # solo — no signal, stay quiet
    if name == "check_availability":
        nc = result.get("not_connected") or []
        if nc:
            return f"Checked calendars ({len(nc)} without one connected)"
        return "Checked everyone's calendars"
    if name == "search_restaurants":
        n = result.get("count", 0)
        return f"Found {n} venue{'' if n == 1 else 's'}" if n else None
    if name == "rank_venues":
        n = result.get("count", 0)
        return f"Ranked {n} option{'' if n == 1 else 's'} by group fit" if n else None
    if name == "check_table_availability":
        status = result.get("status")
        venue = result.get("venue_name") or "the venue"
        labels = {
            "available": f"{venue} has a table",
            "slot_full": f"{venue} is full — finding other times",
            "party_over_max": f"{venue} is too small for the group",
            "closed": f"{venue} is closed that day",
            "timeout": f"Couldn't reach {venue}'s booking system",
        }
        return labels.get(status, "Checked table availability")
    if name == "book_reservation":
        return "Booked the table" if result.get("booked") else "Checking booking details"
    if name == "cancel_booking":
        return "Cancelled the booking" if result.get("cancelled") else "Checking the cancellation policy"
    return None


def _places_from_tool(name: str, result: dict) -> list | None:
    """Venue cards for the UI: prefer ranked venues, fall back to raw search."""
    if name == "rank_venues":
        return result.get("ranked_venues")
    if name == "search_restaurants":
        return result.get("venues")
    return None


def run_agent_stream(user_id: str, group_id: str, message: str, user_timezone: str = None,
                     shared: bool = False, persist: bool = True):
    """Yield (event_type, payload) tuples: ('step', {...}) as tools run, then a
    final ('result', {...}) with the reply and venues. The checkpointer persists
    conversation state by thread_id — no manual history handling needed.

    `user_timezone` is where the sender's device is right now. Injected like the
    ids so day words resolve on the user's calendar while clock times stay on the
    venue's; the model can't override it.

    `shared` marks a group/plan thread (messages get the sender's name). `persist=False`
    leaves saving the messages to the caller (the conversation API already saved the
    user's message and saves the reply itself)."""
    config = {"configurable": {
        "thread_id": group_id,       # per-conversation session id (per-chat isolation)
        "group_id": group_id,
        "user_id": user_id,
        "user_timezone": user_timezone,
    }, "recursion_limit": 2 * MAX_TOOL_CALLS + 1}

    places: list = []
    reply = ""
    last_tool_message = ""

    if persist:
        save_message(group_id, user_id, message)

    chunks = agent.stream(
        {"messages": [{"role": "user", "content": _tag_sender(user_id, group_id, message, shared)}]},
        config=config,
        stream_mode="updates",
    )
    while True:
        try:
            chunk = next(chunks)
        except StopIteration:
            break
        except GraphRecursionError:
            reply = GAVE_UP
            break
        for node, update in chunk.items():
            for msg in (update or {}).get("messages", []) or []:
                kind = msg.__class__.__name__
                if kind == "ToolMessage":
                    result = _parse_tool_result(msg)
                    if isinstance(result, dict) and result.get("message"):
                        last_tool_message = result["message"]
                    step = _step_for_tool(getattr(msg, "name", ""), result)
                    if step:
                        yield "step", {"type": "step", "text": step}
                    got = _places_from_tool(getattr(msg, "name", ""), result)
                    if got:
                        places = got
                elif kind == "AIMessage":
                    # The final assistant turn has text and no pending tool calls.
                    if not getattr(msg, "tool_calls", None):
                        text = _msg_text(msg)
                        if text.strip():
                            reply = text

    if not reply.strip():
        # The model can end a turn with no words after a tool call (e.g. saving a preference).
        reply = last_tool_message or "Got it."
    if reply and persist:
        save_message(group_id, user_id, reply, sender_type="agent")

    yield "result", {
        "type": "result",
        "reply": reply,
        "places": places,
    }


def run_agent(user_id: str, group_id: str, message: str, user_timezone: str = None) -> dict:
    """Non-streaming convenience: run the agent and return the final result dict."""
    final = {"reply": "", "places": []}
    for event_type, payload in run_agent_stream(user_id, group_id, message, user_timezone):
        if event_type == "result":
            final = payload
    return final
