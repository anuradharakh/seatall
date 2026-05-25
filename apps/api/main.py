from dotenv import load_dotenv
load_dotenv()

import json

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.schemas.chat import ChatRequest
from app.agents.graph import chat_graph
from app.state.memory import GROUP_MEMORY
from app.services.user_db import (
    get_user_profile,
    get_user_groups_list,
    find_mentioned_users,
    record_recent_contacts,
    get_recent_contacts,
)
from app.services.group_resolver import (
    resolve_group_name,
    aggregate_group_preferences,
    get_group_availability_range,
)
from app.data.mock_users import MOCK_USERS, MOCK_GROUPS

app = FastAPI(title="SeatAll POC API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/users")
def list_users():
    return list(MOCK_USERS.values())

@app.get("/users/{user_id}")
def get_user(user_id: str):
    profile = get_user_profile(user_id)
    if not profile:
        return {"error": "user_not_found"}
    return profile


@app.get("/users/{user_id}/groups")
def get_user_groups(user_id: str):
    return get_user_groups_list(user_id)


def _record_plan_participants(user_id: str, message: str, group_info: dict) -> None:
    """Remember who this plan involved: resolved group members + names mentioned."""
    people = []
    gi = group_info or {}
    if gi.get("resolved"):
        for m in (gi.get("preferences", {}) or {}).get("members", []) or []:
            if m.get("user_id") != user_id:
                people.append({"user_id": m.get("user_id"), "name": m.get("name")})
    people += find_mentioned_users(message, user_id)
    record_recent_contacts(user_id, people)


@app.get("/users/{user_id}/recent-contacts")
def recent_contacts(user_id: str, limit: int = 8):
    return get_recent_contacts(user_id, limit=limit)


@app.post("/chat")
def chat(req: ChatRequest):
    # Track group conversation memory
    group = GROUP_MEMORY.setdefault(req.group_id, {"messages": [], "last_places": []})

    # Snapshot the conversation *before* this turn so the graph sees prior context.
    history = list(group.get("messages", []))
    last_places = group.get("last_places", [])

    group["messages"].append({
        "role": "user",
        "user_id": req.user_id,
        "text": req.message,
    })

    # Build the initial state for the graph
    result = chat_graph.invoke({
        "group_id": req.group_id,
        "user_id": req.user_id,
        "message": req.message,
        "history": history,
        "last_places": last_places,
        "user_profile": {},
        "intent": "",
        "should_search_places": False,
        "preferences": {},
        "booking": {},
        "needs_clarification": False,
        "missing_slots": [],
        "pending_booking": group.get("pending_booking", {}),
        "awaiting_clarification": group.get("awaiting_clarification", False),
        "group_info": {},
        "availability": {},
        "places": [],
        "consensus": {},
        "reply": "",
    })

    # Persist the assistant's reply, and remember any venues surfaced this turn so
    # follow-up questions ("why that one?", "anything cheaper?") have context.
    group["messages"].append({
        "role": "assistant",
        "text": result["reply"],
    })
    if result.get("places"):
        group["last_places"] = result["places"]

    _record_plan_participants(req.user_id, req.message, result.get("group_info", {}))

    group["pending_booking"] = result.get("pending_booking", {})
    group["awaiting_clarification"] = result.get("awaiting_clarification", False)

    return {
        "reply": result["reply"],
        "intent": result["intent"],
        "booking": result.get("booking", {}),
        "extracted_preferences": result["preferences"],
        "group_info": result["group_info"],
        "availability": result["availability"],
        "consensus": result["consensus"],
        "places": result["places"],
        "group_memory": group,
    }


def _step_for_node(node: str, update: dict) -> str | None:
    """Turn a graph node's actual output into a human-readable 'thinking' step."""
    update = update or {}

    if node == "load_profile":
        gi = update.get("group_info", {}) or {}
        if gi.get("resolved"):
            return f"Resolved {gi.get('group_name')} ({gi.get('member_count')} members)"
        name = (update.get("user_profile") or {}).get("name", "you")
        return f"Loaded {name}'s profile"

    if node == "intent_router":
        prefs = update.get("preferences", {}) or {}
        if update.get("should_search_places"):
            what = prefs.get("search_query") or (
                f"{prefs.get('cuisine')} spots" if prefs.get("cuisine") else "places"
            )
            city = prefs.get("city")
            where = f" in {city}" if city else ""
            return f"Understood: find {what}{where}"
        return "Reading your message"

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

    if node == "response_node":
        return "Writing your recommendation"

    if node == "clarify":
        return "Asking for a few details"

    if node == "general_reply":
        return "Thinking it over"

    return None


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@app.post("/chat/stream")
def chat_stream(req: ChatRequest):
    """
    Same planning pipeline as /chat, but streams each real step as the graph
    executes (Server-Sent Events), then a final 'result' event with the reply
    and venues. Falls back gracefully: a client that can't read the stream
    incrementally still receives every event once the response completes.
    """
    group = GROUP_MEMORY.setdefault(req.group_id, {"messages": [], "last_places": []})

    history = list(group.get("messages", []))
    last_places = group.get("last_places", [])

    group["messages"].append({
        "role": "user",
        "user_id": req.user_id,
        "text": req.message,
    })

    initial_state = {
        "group_id": req.group_id,
        "user_id": req.user_id,
        "message": req.message,
        "history": history,
        "last_places": last_places,
        "user_profile": {},
        "intent": "",
        "should_search_places": False,
        "preferences": {},
        "booking": {},
        "needs_clarification": False,
        "missing_slots": [],
        "pending_booking": group.get("pending_booking", {}),
        "awaiting_clarification": group.get("awaiting_clarification", False),
        "group_info": {},
        "availability": {},
        "places": [],
        "consensus": {},
        "reply": "",
    }

    def event_stream():
        acc = dict(initial_state)
        try:
            for chunk in chat_graph.stream(initial_state, stream_mode="updates"):
                for node, update in chunk.items():
                    if isinstance(update, dict):
                        acc.update(update)
                    text = _step_for_node(node, update if isinstance(update, dict) else {})
                    if text:
                        yield _sse({"type": "step", "text": text})

            reply = acc.get("reply", "")
            places = acc.get("places", []) or []

            group["messages"].append({"role": "assistant", "text": reply})
            if places:
                group["last_places"] = places

            _record_plan_participants(req.user_id, req.message, acc.get("group_info", {}))

            group["pending_booking"] = acc.get("pending_booking", {})
            group["awaiting_clarification"] = acc.get("awaiting_clarification", False)

            yield _sse({
                "type": "result",
                "reply": reply,
                "intent": acc.get("intent", ""),
                "booking": acc.get("booking", {}),
                "extracted_preferences": acc.get("preferences", {}),
                "group_info": acc.get("group_info", {}),
                "availability": acc.get("availability", {}),
                "consensus": acc.get("consensus", {}),
                "places": places,
            })
        except Exception as e:
            yield _sse({"type": "error", "text": "Sorry — I couldn't finish that.", "detail": str(e)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/groups/{group_id}")
def get_group(group_id: str):
    return GROUP_MEMORY.get(group_id, {})