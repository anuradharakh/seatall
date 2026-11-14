from app.env import load_env
load_env()  # apps/api/.env only (see app/env.py)

import json
import logging
from contextlib import asynccontextmanager
import os
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, HTMLResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.schemas.chat import ChatRequest

# /chat and /chat/stream run the ReAct agent (orchestrator + tools + Postgres memory).
log = logging.getLogger("uvicorn.error")  # shows in the `make api` terminal
from app.persistence import plans as plan_store
from app.chat.broker import broker
from app.startup_checks import check_prod_settings
from app.routers.auth import router as auth_router
from app.routers.calendar import router as calendar_router
from app.routers.chat import router as chat_router
from app.routers.memory import router as memory_router
from app.routers.places import router as places_router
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
from app.security.current_user import CurrentUser, OwnAccount, user_from_request

@asynccontextmanager
async def lifespan(_app):
    check_prod_settings()   # production only: stop at once, naming every missing setting
    broker.start()          # one LISTEN connection for live chat
    yield
    await broker.stop()


_prod = os.getenv("SEATALL_ENV", "local").lower() in ("prod", "production")
app = FastAPI(title="SeatAll POC API", lifespan=lifespan,
              docs_url=None if _prod else "/docs", redoc_url=None if _prod else "/redoc", openapi_url=None if _prod else "/openapi.json")
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(stream_router)
app.include_router(social_router)
app.include_router(plans_router)
app.include_router(places_router)
app.include_router(memory_router)
app.include_router(calendar_router)


@app.exception_handler(OperationalError)
async def database_unavailable(_request, exc):
    """The database can't be reached: say so plainly (503) instead of a bare 500, and keep serving /health."""
    log.error("database unavailable: %s", str(exc).splitlines()[0][:200])
    return JSONResponse(status_code=503, content={"detail": "The database is unavailable right now. Please try again shortly."})

# Cookies need named origins (a browser refuses "*" with credentials). Production lists the web app's address in SEATALL_WEB_ORIGINS
# (comma separated); locally any localhost port is allowed, so the web app, previews and the browser tests all work.
_web_origins = [o.strip() for o in os.getenv("SEATALL_WEB_ORIGINS", "").split(",") if o.strip()]
_local = os.getenv("SEATALL_ENV", "local").lower() not in ("prod", "production")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_web_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?" if _local else None,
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


@app.get("/api/stats/seated")
def seated_this_month():
    """The landing screen's "N seated this month" (readiness plan C1): people at booked tables this calendar month
    (Chicago time), counted from confirmed bookings. One total, no names: it's shown before anyone signs in."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from sqlalchemy import func, select
    from app.db.models import Booking
    from app.db.session import session_scope
    now = datetime.now(ZoneInfo("America/Chicago"))
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1))
    with session_scope() as s:
        people = s.scalar(select(func.coalesce(func.sum(Booking.party_size), 0)).where(
            Booking.status == "confirmed", Booking.start_at >= start, Booking.start_at < end))
    return {"people": int(people), "month": start.strftime("%B")}


@app.get("/health")
def health():
    return {"status": "ok"}

LANDING_FIRST = ["alberto", "anu", "beste", "minhae"]     # the people we demo with, in this order


def _never_filled_in(person: dict) -> bool:
    """Has told SeatAll nothing (every preference unanswered) and has not declined to: shown as a guest."""
    unanswered = all(v is None for v in (person.get("preferences") or {}).values())
    return unanswered and not (person.get("meta") or {}).get("declined")


@app.get("/users")
def list_users(me: CurrentUser):
    """Everyone, once you are signed in (the app looks yourself up here): the demo people first, each labelled member or guest, with last names."""
    from app.data.directory import USERS
    users = []
    for uid, flat in MOCK_USERS.items():
        full = USERS.get(uid) or {}
        users.append({**flat, "handle": full.get("handle"), "last_name": full.get("last_name"),
                      "account_label": "Guest" if _never_filled_in(full) else "SeatAll member"})
    rank = {h: i for i, h in enumerate(LANDING_FIRST)}
    return sorted(users, key=lambda u: rank.get(u["handle"], len(rank)))      # stable: the rest keep their order


@app.get("/users/{user_id}")
def get_user(user_id: OwnAccount):
    profile = get_user_profile(user_id)
    if not profile:
        return {"error": "user_not_found"}
    return profile


@app.get("/users/{user_id}/groups")
def get_user_groups(user_id: OwnAccount):
    return get_user_groups_list(user_id)


@app.get("/users/{user_id}/recent-contacts")
def recent_contacts(user_id: OwnAccount, limit: int = 8):
    return get_recent_contacts(user_id, limit=limit)


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: str, user_id: CurrentUser):
    """A plan from the database. Only its participants may read it (real login: S12)."""
    from app.services import booking_sync
    booking_sync.reconcile_plan(plan_id)      # picks up a venue-side cancellation (throttled)
    status, view = plan_store.get_plan_view(plan_id, user_id, opened=True)
    if status == "not_found":
        raise HTTPException(status_code=404, detail="Plan not found")
    if status == "forbidden":
        raise HTTPException(status_code=403, detail="Not a participant of this plan")
    return view


@app.post("/api/plans/{plan_id}/cancel")
def cancel_plan_booking(plan_id: str, user_id: CurrentUser, confirm: bool = False):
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
def demo_venue_cancel(plan_id: str, user_id: CurrentUser, reason: str | None = None):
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
def availability(me: CurrentUser, user_ids: str, days_ahead: int = 7):
    """Generic availability for one or many users (comma-separated user_ids)."""
    ids = [u.strip() for u in user_ids.split(",") if u.strip()]
    return get_availability(ids, days_ahead=days_ahead)


SORRY = "Sorry, I couldn't finish that. Please try again."


def _known_user(user_id: str) -> None:
    """The sender must be a real SeatAll user (A3): no fallback person, no ghost runs."""
    from app.data import directory
    if user_id in directory.USERS:
        return
    directory.refresh()                     # someone added since the 30 s cache was filled
    if user_id not in directory.USERS:
        raise HTTPException(status_code=400, detail="Unknown user: pick who you are first.")


@app.post("/chat")
def chat(req: ChatRequest, request: Request):
    from app.agents.runner import run_agent
    req.user_id = user_from_request(request, req.user_id)           # the signed-in person, whatever the body says
    _known_user(req.user_id)
    try:
        result = run_agent(req.user_id, req.group_id, req.message, req.user_timezone)
    except Exception:
        log.exception("agent turn failed (user=%s, chat=%s)", req.user_id, req.group_id)
        result = {"reply": SORRY, "places": []}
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


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@app.post("/chat/stream")
def chat_stream(req: ChatRequest, request: Request):
    """Same agent as /chat, but streams each real step as the agent runs (Server-Sent Events), then a final
    'result' event with the reply and venues. A turn that fails ends with an 'error' event, not a broken stream."""
    from app.agents.runner import run_agent_stream
    req.user_id = user_from_request(request, req.user_id)           # the signed-in person, whatever the body says
    _known_user(req.user_id)
    message, shown = req.message, None
    if req.again_plan_id:
        # the first reply after "Plan it again": SeatAll's line is kept in the chat, the agent gets it as context
        from app.chat import again
        message, shown = again.private_turn(req.group_id, req.again_plan_id, req.user_id, req.message)
    if req.mood_id:
        # a request that came from a saved mood: the agent also gets the words typed with the mood, not shown anywhere
        from app.memory import moods
        note = moods.agent_note(req.user_id, req.mood_id)
        if note:
            shown = shown or message
            message = moods.with_note(message, note)

    def agent_events():
        try:
            for _etype, payload in run_agent_stream(req.user_id, req.group_id, message, req.user_timezone, shown=shown):
                yield _sse(payload)
        except Exception as e:
            log.exception("agent turn failed (user=%s, chat=%s)", req.user_id, req.group_id)
            yield _sse({"type": "error", "text": "Sorry — I couldn't finish that.", "detail": str(e)})

    return StreamingResponse(
        agent_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Last: the web app's files, when a build is present (production). It answers any GET no API route did.
from app.web_static import mount_web
mount_web(app)
