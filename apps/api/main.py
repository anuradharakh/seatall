from app.env import load_env
load_env()  # apps/api/.env only (see app/env.py)

import json
import logging
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, HTMLResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.schemas.chat import ChatRequest
from app.agents.graph import chat_graph

# /chat and /chat/stream use the ReAct orchestrator (agent + tools + Postgres memory).
# SEATALL_USE_AGENT=false switches back to the legacy fixed graph (no saved memory).
USE_AGENT = os.getenv("SEATALL_USE_AGENT", "true").lower() in ("1", "true", "yes")
log = logging.getLogger("uvicorn.error")  # shows in the `make api` terminal
from app.state.memory import GROUP_MEMORY
from app.persistence import plans as plan_store, tokens
from app.chat.broker import broker
from app.routers.chat import router as chat_router
from app.routers.memory import router as memory_router
from app.routers.plans import router as plans_router
from app.routers.social import router as social_router
from app.routers.stream import router as stream_router
from app.services import google_calendar
from app.services.availability_service import get_availability
from app.services.user_db import (
    get_user_profile,
    get_user_groups_list,
    find_mentioned_users,
    get_recent_contacts,
)
from app.services.group_resolver import (
    resolve_group_name,
    aggregate_group_preferences,
    get_group_availability_range,
)
from app.data.directory import MOCK_USERS, MOCK_GROUPS

@asynccontextmanager
async def lifespan(_app):
    broker.start()          # one LISTEN connection for live chat
    yield
    await broker.stop()


app = FastAPI(title="SeatAll POC API", lifespan=lifespan)
app.include_router(chat_router)
app.include_router(stream_router)
app.include_router(social_router)
app.include_router(plans_router)
app.include_router(memory_router)


@app.exception_handler(OperationalError)
async def database_unavailable(_request, exc):
    """The database can't be reached: say so plainly (503) instead of a bare 500, and keep serving /health."""
    log.error("database unavailable: %s", str(exc).splitlines()[0][:200])
    return JSONResponse(status_code=503, content={"detail": "The database is unavailable right now. Please try again shortly."})

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health/ready")
def ready():
    """Readiness: 200 only when the database answers (/health stays a plain liveness check)."""
    from app.db.session import session_scope
    with session_scope() as s:
        s.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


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


def _record_plan_participants(chat_id: str, user_id: str, message: str, group_info: dict) -> None:
    """Fallback pipeline: record who this plan involved (resolved group members + names mentioned)
    on the chat's plan, so recent contacts and voting work for it too."""
    gi = group_info or {}
    ids = [user_id]
    if gi.get("resolved"):
        ids += [m.get("user_id") for m in (gi.get("preferences", {}) or {}).get("members", []) or []]
    ids += [u["user_id"] for u in find_mentioned_users(message, user_id)]
    plan_store.record_participants(chat_id, user_id, gi.get("group_id"), [i for i in dict.fromkeys(ids) if i])


@app.get("/users/{user_id}/recent-contacts")
def recent_contacts(user_id: str, limit: int = 8):
    return get_recent_contacts(user_id, limit=limit)


# ── Google Calendar sync ──────────────────────────────────────────────────────

def _callback_html(message: str, ok: bool = True) -> str:
    color = "#2F7A4D" if ok else "#B33405"
    return f"""<!doctype html><html><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>SeatAll · Calendar</title></head>
<body style="font-family:-apple-system,system-ui,sans-serif;background:#FAF3EA;color:#241F1B;
display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center">
<div style="max-width:340px;padding:24px">
<div style="font-size:42px;margin-bottom:8px">{'✅' if ok else '⚠️'}</div>
<h2 style="color:{color};margin:0 0 8px">{'Calendar connected' if ok else 'Not connected'}</h2>
<p style="color:#7A6D63;line-height:1.5">{message}</p>
</div>
<script>setTimeout(function(){{window.close();}},2500);</script>
</body></html>"""


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: str, user_id: str):
    """A plan from the database. Only its participants may read it (real login: S12)."""
    status, view = plan_store.get_plan_view(plan_id, user_id)
    if status == "not_found":
        raise HTTPException(status_code=404, detail="Plan not found")
    if status == "forbidden":
        raise HTTPException(status_code=403, detail="Not a participant of this plan")
    return view


@app.post("/api/plans/{plan_id}/cancel")
def cancel_plan_booking(plan_id: str, user_id: str, confirm: bool = False):
    """Cancel the plan's booking (organizer only). Without confirm=true it only
    previews the cancellation policy and fee."""
    from app.services import booking_flow
    result = booking_flow.cancel_booking(plan_id, user_id, confirm)
    if result.get("reason") == "not_organizer":
        raise HTTPException(status_code=403, detail=result["message"])
    if result.get("reason") in ("no_plan", "no_booking"):
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@app.get("/calendar/google/connect")
def calendar_connect(user_id: str):
    """Return the Google consent URL for this user to start the OAuth flow."""
    if not google_calendar.is_configured():
        return {
            "configured": False,
            "auth_url": None,
            "error": "Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in apps/api/.env",
        }
    login_hint = (get_user_profile(user_id) or {}).get("email")
    return {
        "configured": True,
        "auth_url": google_calendar.build_auth_url(state=user_id, login_hint=login_hint),
    }


@app.get("/calendar/google/callback")
def calendar_callback(code: str = None, state: str = None, error: str = None):
    """OAuth redirect target: exchange the code and store the token for the user."""
    if error or not code or not state:
        return HTMLResponse(_callback_html("Connection was cancelled.", ok=False))
    try:
        tok = google_calendar.exchange_code(code)
        tokens.save_token(state, tok)
        email = tok.get("email") or "your account"
        return HTMLResponse(
            _callback_html(f"Connected {email}. You can close this tab and return to SeatAll.")
        )
    except Exception as e:
        return HTMLResponse(_callback_html(f"Couldn't connect: {e}", ok=False))


@app.get("/users/{user_id}/calendar/status")
def calendar_status(user_id: str):
    tok = tokens.get_token(user_id)
    return {
        "connected": bool(tok),
        "provider": "google" if tok else None,
        "email": tok.get("email") if tok else None,
        "configured": google_calendar.is_configured(),
    }


@app.post("/users/{user_id}/calendar/disconnect")
def calendar_disconnect(user_id: str):
    tokens.delete_token(user_id)
    return {"connected": False}


@app.get("/availability")
def availability(user_ids: str, days_ahead: int = 7):
    """Generic availability for one or many users (comma-separated user_ids)."""
    ids = [u.strip() for u in user_ids.split(",") if u.strip()]
    return get_availability(ids, days_ahead=days_ahead)


@app.post("/chat")
def chat(req: ChatRequest):
    if USE_AGENT:
        from app.agents.runner import run_agent
        result = run_agent(req.user_id, req.group_id, req.message, req.user_timezone)
        return {
            "reply": result.get("reply", ""),
            "intent": "agent",
            "booking": {},
            "extracted_preferences": {},
            "group_info": {},
            "availability": {},
            "consensus": {},
            "places": result.get("places", []),
        }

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
        "user_timezone": req.user_timezone,
        "history": history,
        "last_places": last_places,
        "user_profile": {},
        "intent": "",
        "should_search_places": False,
        "preferences": {},
        "booking": {},
        "needs_clarification": False,
        "missing_slots": [],
        "asked_participants": group.get("asked_participants", False),
        "unknown_participants": [],
        "asked_unknown": group.get("asked_unknown", False),
        "last_search_signature": group.get("last_search_signature", ""),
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

    _record_plan_participants(req.group_id, req.user_id, req.message, result.get("group_info", {}))

    group["last_search_signature"] = result.get("last_search_signature", "")
    group["asked_participants"] = result.get("asked_participants", False)
    group["asked_unknown"] = result.get("asked_unknown", False)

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

    # Only the group resolution carries signal here; a solo profile load is the same
    # every turn, so we stay quiet on it (the stream also dedupes this vs last turn).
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
    if USE_AGENT:
        from app.agents.runner import run_agent_stream

        def agent_events():
            try:
                for _etype, payload in run_agent_stream(
                    req.user_id, req.group_id, req.message, req.user_timezone
                ):
                    yield _sse(payload)
            except Exception as e:
                log.exception("agent turn failed (user=%s, chat=%s)", req.user_id, req.group_id)
                yield _sse({"type": "error", "text": "Sorry — I couldn't finish that.", "detail": str(e)})

        return StreamingResponse(
            agent_events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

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
        "user_timezone": req.user_timezone,
        "history": history,
        "last_places": last_places,
        "user_profile": {},
        "intent": "",
        "should_search_places": False,
        "preferences": {},
        "booking": {},
        "needs_clarification": False,
        "missing_slots": [],
        "asked_participants": group.get("asked_participants", False),
        "unknown_participants": [],
        "asked_unknown": group.get("asked_unknown", False),
        "last_search_signature": group.get("last_search_signature", ""),
        "group_info": {},
        "availability": {},
        "places": [],
        "consensus": {},
        "reply": "",
    }

    # Steps that stay identical turn-to-turn (group resolution, calendar check) are
    # only worth showing when they change; the rest of the pipeline always shows.
    DEDUP_NODES = {"load_profile", "availability_node"}
    prev_steps = group.get("last_step_texts", {})

    def event_stream():
        acc = dict(initial_state)
        step_texts = {}
        try:
            for chunk in chat_graph.stream(initial_state, stream_mode="updates"):
                for node, update in chunk.items():
                    if isinstance(update, dict):
                        acc.update(update)
                    text = _step_for_node(node, update if isinstance(update, dict) else {})
                    if not text:
                        continue
                    step_texts[node] = text
                    # Skip a sticky step if it's unchanged from last turn.
                    if node in DEDUP_NODES and prev_steps.get(node) == text:
                        continue
                    yield _sse({"type": "step", "text": text})

            group["last_step_texts"] = step_texts

            reply = acc.get("reply", "")
            places = acc.get("places", []) or []

            group["messages"].append({"role": "assistant", "text": reply})
            if places:
                group["last_places"] = places

            _record_plan_participants(req.group_id, req.user_id, req.message, acc.get("group_info", {}))

            group["last_search_signature"] = acc.get("last_search_signature", "")
            group["asked_participants"] = acc.get("asked_participants", False)
            group["asked_unknown"] = acc.get("asked_unknown", False)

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
            log.exception("chat turn failed (user=%s, chat=%s)", req.user_id, req.group_id)
            yield _sse({"type": "error", "text": "Sorry — I couldn't finish that.", "detail": str(e)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/groups/{group_id}")
def get_group(group_id: str):
    return GROUP_MEMORY.get(group_id, {})