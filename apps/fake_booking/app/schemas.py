from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Venue(StrictModel):
    venue_id: str
    google_place_id: str | None = None
    name: str
    address: str
    timezone: str
    min_party_size: int
    max_party_size: int
    booking_enabled: bool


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


class GuestDetails(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    phone: str | None = Field(default=None, max_length=40)


class ReservationCreate(StrictModel):
    hold_token: str = Field(min_length=1)
    user_id: str = Field(min_length=1, max_length=100)
    guest: GuestDetails
    special_requests: str | None = Field(default=None, max_length=500)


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


class StateSummary(StrictModel):
    venues: int
    slots: int
    open_slots: int
    holds_by_status: dict[str, int]
    reservations_by_status: dict[str, int]

