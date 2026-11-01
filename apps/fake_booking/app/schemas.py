from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GooglePlaceRegistration(BaseModel):
    """Accept the normalized Places result, including optional unused metadata."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    place_id: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=500)
    address: str = Field(min_length=1, max_length=1000)
    timezone: str = "America/Chicago"
    # Google Places priceLevel: an enum name such as PRICE_LEVEL_EXPENSIVE, or 0-4.
    price_level: str | int | None = None
    # Google Places servesBrunch / servesLunch; None when Google doesn't say. Used only when
    # the venue is first registered, to pick its service times.
    serves_brunch: bool | None = None
    serves_lunch: bool | None = None

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use an IANA timezone, such as America/Chicago.") from exc
        return value

    @field_validator("price_level")
    @classmethod
    def valid_price_level(cls, value: str | int | None) -> str | int | None:
        if isinstance(value, int) and not 0 <= value <= 4:
            raise ValueError("Numeric price levels must be between 0 and 4.")
        if isinstance(value, str) and len(value) > 50:
            raise ValueError("Price level must be a Google Places priceLevel name.")
        return value


class CancellationPolicy(StrictModel):
    """Simulated late-cancellation fee; no payment is ever collected."""

    fee_cents: int
    currency: Literal["USD"] = "USD"
    free_cancellation_hours: int


class Venue(StrictModel):
    venue_id: str
    google_place_id: str | None = None
    name: str
    address: str
    timezone: str
    min_party_size: int
    max_party_size: int
    booking_enabled: bool
    price_level: str | None = None
    cancellation_policy: CancellationPolicy | None = None
    booking_mode: Literal["demo"] = "demo"


class AvailabilitySlot(StrictModel):
    slot_id: str
    starts_at: datetime
    ends_at: datetime
    seating_type: str
    remaining_capacity: int


class AvailabilityResponse(StrictModel):
    venue: Venue
    date: date
    party_size: int
    slots: list[AvailabilitySlot]


class HoldCreate(StrictModel):
    slot_id: str
    user_id: str = Field(min_length=1, max_length=100)
    party_size: int = Field(ge=1, le=20)


class HoldResponse(StrictModel):
    hold_id: str
    hold_token: str
    slot_id: str
    venue_id: str
    user_id: str
    party_size: int
    status: Literal["held", "confirmed", "expired", "released"]
    expires_at: datetime
    created_at: datetime
    booking_mode: Literal["demo"] = "demo"


class GuestDetails(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    phone: str | None = Field(default=None, max_length=40)


class ReservationCreate(StrictModel):
    hold_token: str = Field(min_length=1)
    user_id: str = Field(min_length=1, max_length=100)
    guest: GuestDetails
    special_requests: str | None = Field(default=None, max_length=500)
    accept_cancellation_policy: bool = False


class ReservationResponse(StrictModel):
    reservation_id: str
    confirmation_code: str
    hold_id: str
    slot_id: str
    venue_id: str
    venue_name: str
    user_id: str
    guest: GuestDetails
    party_size: int
    starts_at: datetime
    ends_at: datetime
    seating_type: str
    special_requests: str | None = None
    status: Literal["confirmed", "cancelled"]
    created_at: datetime
    cancelled_at: datetime | None = None
    cancelled_by: Literal["guest", "venue"] | None = None
    cancellation_policy: CancellationPolicy | None = None
    free_cancellation_until: datetime | None = None
    cancellation_fee_charged_cents: int = 0
    booking_mode: Literal["demo"] = "demo"


class StateSummary(StrictModel):
    venues: int
    slots: int
    open_slots: int
    holds_by_status: dict[str, int]
    reservations_by_status: dict[str, int]


class ReservationEvent(StrictModel):
    event_id: int
    reservation_id: str
    type: Literal["confirmed", "cancelled"]
    actor: Literal["guest", "venue", "system"]
    data: dict | None = None
    created_at: datetime


class VenueCancel(StrictModel):
    reason: str | None = Field(default=None, max_length=200)
