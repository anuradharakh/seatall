import hmac
import logging
import os
import time
from datetime import date
from uuid import uuid4
from typing import Annotated, Literal

from fastapi import FastAPI, Header, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import booking_env
from app.errors import BookingError
from app.schemas import (
    AvailabilityResponse,
    GooglePlaceRegistration,
    HoldCreate,
    HoldResponse,
    ReservationCreate,
    ReservationEvent,
    ReservationResponse,
    StateSummary,
    Venue,
    VenueCancel,
)
from app.store import BookingStore


store = BookingStore(
    hold_minutes=int(os.getenv("FAKE_BOOKING_HOLD_MINUTES", "5")),
    seed_days=int(os.getenv("FAKE_BOOKING_SEED_DAYS", "14")),
)

app = FastAPI(
    title="SeatAll Demo Booking Provider",
    version="0.2.0",
    description=(
        "Register Google Places results to simulate availability, expiring holds, "
        "confirmations, and cancellations. All bookings are demos; "
        "no reservation is made with a restaurant."
    ),
)

# Called server to server by the SeatAll backend, so browsers get no CORS access unless listed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("BOOKING_CORS_ORIGINS", "").split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

log = logging.getLogger("booking")
if not log.handlers and not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
OPEN_PATHS = {"/health", "/health/ready"}   # probes need no credential
KEY_HEADER = "X-Service-Key"


def service_key() -> str:
    return os.getenv("BOOKING_API_KEY", "")


def check_settings() -> None:
    """Outside local development the service must not start without its credential."""
    if booking_env() != "local" and not service_key():
        raise RuntimeError(f"BOOKING_API_KEY must be set when BOOKING_ENV is {booking_env()!r}.")


check_settings()


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"code": code, "message": message}})


@app.middleware("http")
async def guard_and_log(request: Request, call_next):
    """Require the service credential, tag the request with an id, and log it without personal data."""
    request_id = request.headers.get("X-Request-Id") or uuid4().hex[:12]
    started = time.perf_counter()
    key = service_key()
    if key and request.url.path not in OPEN_PATHS and request.method != "OPTIONS":
        supplied = request.headers.get(KEY_HEADER, "")
        if not hmac.compare_digest(supplied.encode(), key.encode()):
            response = _error(401, "unauthorized", "A valid service key is required.")
        else:
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    # Path only: query strings and bodies can hold user ids, names and emails.
    log.info("%s %s %s %.0fms id=%s", request.method, request.url.path, response.status_code,
             (time.perf_counter() - started) * 1000, request_id)
    return response


def demo_tools_enabled() -> bool:
    default = "true" if booking_env() == "local" else "false"
    return os.getenv("BOOKING_DEMO_TOOLS", default).lower() in ("1", "true", "yes")


def require_debug_tools() -> None:
    """Reset and state dumps are for local and demo environments, never prod."""
    if booking_env() == "prod":
        raise BookingError(404, "not_found", "Not found.")


@app.exception_handler(BookingError)
async def booking_error_handler(_, exc: BookingError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.get("/")
def root():
    return {
        "service": "SeatAll Demo Booking Provider",
        "version": "0.2.0",
        "storage": "postgres (schema booking)",
        "booking_mode": "demo",
        "environment": booking_env(),
        "docs": "/docs",
    }


@app.get("/health")
def health():
    """Liveness: the process is up (does not touch the database)."""
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Readiness: the database answers and the schema is migrated."""
    try:
        with store.engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM booking.venues LIMIT 1"))
    except Exception as exc:
        # Say why in the log (the error type and its first line, which never carries the password); the caller only sees "unavailable".
        log.warning("readiness check failed: %s: %s", type(exc).__name__, (str(exc).splitlines() or [""])[0][:200])
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok"}


@app.get("/v1/venues", response_model=list[Venue])
def list_venues():
    return store.list_venues()


@app.post("/v1/demo/venues", response_model=Venue)
def register_google_place(request: GooglePlaceRegistration):
    """Register a normalized Google Places result, or return its existing venue.

    This demo endpoint trusts the supplied metadata; it does not call Google.
    Repeated registration never resets slots, holds, or reservations.
    """
    return store.register_google_place(
        place_id=request.place_id,
        name=request.name,
        address=request.address,
        venue_timezone=request.timezone,
        price_level=request.price_level,
        serves_brunch=request.serves_brunch,
        serves_lunch=request.serves_lunch,
    )


@app.get("/v1/venues/by-google-place/{google_place_id}", response_model=Venue)
def venue_by_google_place_id(google_place_id: str):
    return store.find_venue_by_google_place_id(google_place_id)


@app.get("/v1/venues/{venue_id}", response_model=Venue)
def get_venue(venue_id: str):
    return store.get_venue(venue_id)


@app.get("/v1/availability", response_model=AvailabilityResponse)
def availability(
    venue_id: str,
    requested_date: Annotated[date, Query(alias="date")],
    party_size: Annotated[int, Query(ge=1, le=20)],
):
    return store.availability(venue_id, requested_date, party_size)


@app.post(
    "/v1/holds",
    response_model=HoldResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_hold(
    request: HoldCreate,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
):
    return store.create_hold(
        slot_id=request.slot_id,
        user_id=request.user_id,
        party_size=request.party_size,
        idempotency_key=idempotency_key,
    )


@app.get("/v1/holds/{hold_id}", response_model=HoldResponse)
def get_hold(hold_id: str):
    return store.get_hold(hold_id)


@app.delete("/v1/holds/{hold_id}", response_model=HoldResponse)
def release_hold(hold_id: str):
    return store.release_hold(hold_id)


@app.post(
    "/v1/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_reservation(
    request: ReservationCreate,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
):
    return store.confirm_reservation(
        hold_token=request.hold_token,
        user_id=request.user_id,
        guest_name=request.guest.name,
        guest_email=request.guest.email,
        guest_phone=request.guest.phone,
        special_requests=request.special_requests,
        idempotency_key=idempotency_key,
        accept_cancellation_policy=request.accept_cancellation_policy,
    )


@app.get("/v1/reservations", response_model=list[ReservationResponse])
def list_reservations(
    user_id: str | None = None,
    reservation_status: Annotated[
        Literal["confirmed", "cancelled"] | None,
        Query(alias="status"),
    ] = None,
):
    return store.list_reservations(user_id=user_id, status=reservation_status)


@app.get("/v1/reservations/{reservation_id}", response_model=ReservationResponse)
def get_reservation(reservation_id: str):
    return store.get_reservation(reservation_id)


@app.post(
    "/v1/reservations/{reservation_id}/cancel",
    response_model=ReservationResponse,
)
def cancel_reservation(reservation_id: str):
    return store.cancel_reservation(reservation_id)


@app.get("/v1/reservations/{reservation_id}/events", response_model=list[ReservationEvent])
def reservation_events(reservation_id: str, after: int = 0):
    """What happened to a reservation, oldest first. SeatAll reads this to learn why one changed."""
    return store.list_events(reservation_id, after)


@app.post("/v1/demo/reservations/{reservation_id}/venue-cancel", response_model=ReservationResponse)
def venue_cancels(reservation_id: str, request: VenueCancel | None = None):
    """Demo only: the venue cancels a reservation (the guest is never charged).

    Lets a demo show SeatAll noticing a change it did not cause. Enabled by
    BOOKING_DEMO_TOOLS (on by default when BOOKING_ENV is local).
    """
    if not demo_tools_enabled():
        raise BookingError(404, "not_found", "Not found.")
    return store.cancel_reservation(reservation_id, cancelled_by="venue", reason=request.reason if request else None)


@app.get("/v1/debug/state", response_model=StateSummary)
def debug_state():
    """Development-only summary of what is stored (off when BOOKING_ENV is prod)."""
    require_debug_tools()
    return store.state_summary()


@app.post("/v1/debug/reset", response_model=StateSummary)
def debug_reset():
    """Development-only reset: remove all registered venues and booking state (off in prod)."""
    require_debug_tools()
    store.reset()
    return store.state_summary()


@app.post("/v1/internal/expire-holds")
def expire_holds():
    """Expire overdue holds now. A scheduler can call this; it is safe to call from several places at once."""
    return {"expired": store.expire_holds()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8090)
