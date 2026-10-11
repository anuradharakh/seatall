from app.env import load_env
load_env()  # apps/api/.env only (see app/env.py)

import json
import logging
from contextlib import asynccontextmanager
import os
import uuid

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
from app.persistence import plans as plan_store
from app.chat.broker import broker
from app.routers.calendar import router as calendar_router
from app.routers.chat import router as chat_router
from app.routers.memory import router as memory_router
from app.routers.plans import router as plans_router
from app.routers.social import router as social_router
from app.routers.stream import router as stream_router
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
app.include_router(calendar_router)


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

LANDING_FIRST = ["alberto", "anu", "beste", "minhae"]     # the people we demo with, in this order


def _never_filled_in(person: dict) -> bool:
    """Has told SeatAll nothing (every preference unanswered) and has not declined to: shown as a guest."""
    unanswered = all(v is None for v in (person.get("preferences") or {}).values())
    return unanswered and not (person.get("meta") or {}).get("declined")


@app.get("/users")
def list_users():
    """Everyone for the landing screen: the demo people first, each labelled member or guest, with last names."""
    from app.data.directory import USERS
    users = []
    for uid, flat in MOCK_USERS.items():
        full = USERS.get(uid) or {}
        users.append({**flat, "handle": full.get("handle"), "last_name": full.get("last_name"),
                      "account_label": "Guest" if _never_filled_in(full) else "SeatAll member"})
    rank = {h: i for i, h in enumerate(LANDING_FIRST)}
    return sorted(users, key=lambda u: rank.get(u["handle"], len(rank)))      # stable: the rest keep their order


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


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: str, user_id: str):
    """A plan from the database. Only its participants may read it (real login: S12)."""
    from app.services import booking_sync
    booking_sync.reconcile_plan(plan_id)      # picks up a venue-side cancellation (throttled)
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


@app.post("/api/demo/plans/{plan_id}/venue-cancel")
def demo_venue_cancel(plan_id: str, user_id: str, reason: str | None = None):
    """Demo only (SEATALL_DEMO_TOOLS): the venue cancels this plan's reservation. SeatAll notices right away,
    tells the group, and puts the plan back to planning so the agent can offer another table."""
    from app.services import booking_provider, booking_sync
    if not booking_sync.demo_tools_enabled():
        raise HTTPException(status_code=404, detail="Not found")
    status, view = plan_store.get_plan_view(plan_id, user_id)
    if status == "not_found":
        raise HTTPException(status_code=404, detail="Plan not found")
    if status == "forbidden":
        raise HTTPException(status_code=403, detail="Not a participant of this plan")
    booking = next((b for b in view["bookings"] if b["status"] == "confirmed"), None)
    if booking is None:
        raise HTTPException(status_code=404, detail="This plan has no confirmed booking")
    from app.db.models import Booking
    from app.db.session import session_scope
    with session_scope() as s:
        reference = s.get(Booking, uuid.UUID(booking["id"])).external_ref
    try:
        booking_provider.venue_cancel(reference, reason)
    except booking_provider.ProviderUnavailable:
        raise HTTPException(status_code=503, detail="The booking system didn't respond")
    except booking_provider.ProviderError as exc:
        raise HTTPException(status_code=502, detail=exc.message)
    return {"noticed": booking_sync.reconcile_plan(plan_id, force=True)}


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
