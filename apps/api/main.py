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
from app.agents import legacy_runner

# /chat and /chat/stream use the ReAct orchestrator (agent + tools + Postgres memory).
# SEATALL_USE_AGENT=false switches to the fallback fixed pipeline (same Postgres memory, no demo-provider booking).
USE_AGENT = os.getenv("SEATALL_USE_AGENT", "true").lower() in ("1", "true", "yes")
log = logging.getLogger("uvicorn.error")  # shows in the `make api` terminal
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
    return legacy_runner.run(req.group_id, req.user_id, req.message, req.user_timezone)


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

    return StreamingResponse(
        legacy_runner.stream(req.group_id, req.user_id, req.message, req.user_timezone),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
