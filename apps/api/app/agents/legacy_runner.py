"""The fallback pipeline (SEATALL_USE_AGENT=false) on the same Postgres memory as the ReAct agent.

Nothing is kept in Python dicts any more:
  - the conversation: the `messages` table (read before the turn, saved after),
  - what the pipeline remembers between turns (last venues shown, "already asked who is joining",
    the last search): the LangGraph Postgres checkpointer, one thread per chat,
  - who the plan involved and the ranked venues: the plan tables, so votes and recent contacts
    work here too.
It still has no booking through the demo provider; it ends at the OpenTable link as before.
"""

import json
import logging

from app.agents.graph import chat_graph
from app.persistence import plans as plan_store
from app.persistence.messages import recent_history, save_message, shared_conversation_id
from app.services.user_db import find_mentioned_users

log = logging.getLogger("uvicorn.error")

# Carried across turns by the checkpointer; given a default only on a chat's first turn.
# (`transcript` is the private chats' conversation; a group chat reads the messages table instead.)
CARRIED = {"last_places": [], "asked_participants": False, "asked_unknown": False, "last_search_signature": "", "transcript": []}
HISTORY_TURNS = 20


def _config(chat_id: str) -> dict:
    return {"configurable": {"thread_id": chat_id}}


def initial_state(chat_id: str, user_id: str, message: str, user_timezone: str | None) -> dict:
    """Per-turn inputs and resets; whatever the pipeline remembers comes from the checkpoint."""
    remembered = chat_graph.get_state(_config(chat_id)).values or {}
    shared = shared_conversation_id(chat_id)
    history = recent_history(shared, HISTORY_TURNS) if shared else list(remembered.get("transcript") or [])[-HISTORY_TURNS:]
    state = {
        "group_id": chat_id, "user_id": user_id, "message": message, "user_timezone": user_timezone,
        "history": history,
        "user_profile": {}, "intent": "", "should_search_places": False, "preferences": {}, "booking": {},
        "needs_clarification": False, "missing_slots": [], "unknown_participants": [],
        "group_info": {}, "availability": {}, "places": [], "consensus": {}, "reply": "",
    }
    state.update({k: v for k, v in CARRIED.items() if k not in remembered})
    return state


def _record_plan(chat_id: str, user_id: str, message: str, result: dict) -> list:
    """Write who the plan involved and the ranked venues to the plan tables; returns the venues
    with their option ids (the web app needs them to vote)."""
    gi = result.get("group_info") or {}
    ids = [user_id]
    if gi.get("resolved"):
        ids += [m.get("user_id") for m in (gi.get("preferences", {}) or {}).get("members", []) or []]
    ids += [u["user_id"] for u in find_mentioned_users(message, user_id)]
    plan_store.record_participants(chat_id, user_id, gi.get("group_id"), [i for i in dict.fromkeys(ids) if i])
    places = result.get("places") or []
    if places and all(p.get("place_id") for p in places):
        return plan_store.record_options(chat_id, user_id, places)
    return places


def _finish(chat_id: str, user_id: str, message: str, result: dict) -> dict:
    """After a turn: save the reply, remember the venues shown, record the plan."""
    reply = result.get("reply", "")
    save_message(chat_id, user_id, reply, sender_type="agent")
    places = _record_plan(chat_id, user_id, message, result)
    remember = {"last_places": places} if places else {}
    if not shared_conversation_id(chat_id):          # a private chat keeps its own transcript in its thread
        remember["transcript"] = (list(result.get("history") or []) + [
            {"role": "user", "user_id": user_id, "text": message}, {"role": "assistant", "text": reply}])[-2 * HISTORY_TURNS:]
    if remember:
        chat_graph.update_state(_config(chat_id), remember)
    return {
        "reply": reply, "intent": result.get("intent", ""), "booking": result.get("booking", {}),
        "extracted_preferences": result.get("preferences", {}), "group_info": result.get("group_info", {}),
        "availability": result.get("availability", {}), "consensus": result.get("consensus", {}), "places": places,
    }


def run(chat_id: str, user_id: str, message: str, user_timezone: str | None) -> dict:
    """One non-streaming turn."""
    state = initial_state(chat_id, user_id, message, user_timezone)
    save_message(chat_id, user_id, message)
    result = chat_graph.invoke(state, _config(chat_id))
    return _finish(chat_id, user_id, message, result)


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def stream(chat_id: str, user_id: str, message: str, user_timezone: str | None):
    """One streaming turn: a 'step' event as each node finishes, then a final 'result' (or 'error')."""
    state = initial_state(chat_id, user_id, message, user_timezone)
    save_message(chat_id, user_id, message)
    acc = dict(state)
    try:
        for chunk in chat_graph.stream(state, _config(chat_id), stream_mode="updates"):
            for node, update in chunk.items():
                if isinstance(update, dict):
                    acc.update(update)
                text = step_for_node(node, update if isinstance(update, dict) else {})
                if text:
                    yield _sse({"type": "step", "text": text})
        yield _sse({"type": "result", **_finish(chat_id, user_id, message, acc)})
    except Exception as e:
        log.exception("chat turn failed (user=%s, chat=%s)", user_id, chat_id)
        yield _sse({"type": "error", "text": "Sorry — I couldn't finish that.", "detail": str(e)})


def step_for_node(node: str, update: dict) -> str | None:
    """Turn a graph node's actual output into a human-readable 'thinking' step."""
    update = update or {}

    # Only the group resolution carries signal here; a solo profile load is the same
    # every turn, so we stay quiet on it (the same every turn).
    if node == "load_profile":
        gi = update.get("group_info", {}) or {}
        if gi.get("resolved"):
            return f"Resolved {gi.get('group_name')} ({gi.get('member_count')} members)"
        return None

    # "Reading your message" ran on literally every turn — drop it and only speak up
    # when we actually understood a plan to search for.
    if node == "intent_router":
        prefs = update.get("preferences", {}) or {}
        if update.get("should_search_places"):
            what = prefs.get("search_query") or (
                f"{prefs.get('cuisine')} spots" if prefs.get("cuisine") else "places"
            )
            city = prefs.get("city")
            where = f" in {city}" if city else ""
            return f"Understood: find {what}{where}"
        return None

    if node == "availability_node":
        av = update.get("availability", {}) or {}
        not_connected = av.get("not_connected") or []
        if not_connected:
            return f"Checked calendars ({len(not_connected)} without one connected)"
        return "Checked everyone's calendars"

    if node == "planning_node":
        n = len(update.get("places", []) or [])
        return f"Found {n} venue{'' if n == 1 else 's'}"

    if node == "consensus_node":
        n = len(update.get("places", []) or [])
        return f"Ranked {n} option{'' if n == 1 else 's'} by group fit"

    if node == "reservation_node":
        matches = (update.get("consensus", {}) or {}).get("top_matches", []) or []
        bookable = sum(1 for m in matches if m.get("reservation", {}).get("status") == "reservable")
        if matches:
            return f"Checked reservations ({bookable} of {len(matches)} bookable online)"
        return None

    if node == "clarify":
        return "Asking for a few details"

    # response_node ("Writing your recommendation") and general_reply ("Thinking it
    # over") were pure filler shown every turn — the reply itself is the signal.
    return None
