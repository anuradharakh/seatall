import os
from datetime import date
from typing import Annotated, Literal

from fastapi import FastAPI, Header, Query, status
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
    ReservationResponse,
    StateSummary,
    Venue,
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    except Exception:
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


@app.get("/v1/debug/state", response_model=StateSummary)
def debug_state():
    """Development-only summary of what is stored."""
    return store.state_summary()


@app.post("/v1/debug/reset", response_model=StateSummary)
def debug_reset():
    """Development-only reset: remove all registered venues and booking state."""
    store.reset()
    return store.state_summary()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8090)
