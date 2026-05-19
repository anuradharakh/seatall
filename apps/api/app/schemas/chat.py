from pydantic import BaseModel, Field
from typing import Optional, List


# ── API Request / Response ────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    group_id: str = "demo_group"
    user_id: str = "user_001"
    message: str


class ChatResponse(BaseModel):
    reply: str
    extracted_preferences: dict
    group_info: dict
    availability: dict
    consensus: dict
    places: list


# ── Intent Parser Models ──────────────────────────────────────────────────────

class VenuePreferences(BaseModel):
    cuisine: Optional[str] = Field(default=None, description="Type of cuisine preferred")
    atmosphere: Optional[str] = Field(default=None, description="Desired atmosphere or vibe")
    budget_min: Optional[int] = Field(default=None, description="Minimum budget per person in USD")
    budget_max: Optional[int] = Field(default=None, description="Maximum budget per person in USD")


class BookingRequest(BaseModel):
    user_id: str = Field(description="Unique user identifier")
    party_size: Optional[int] = Field(default=None, description="Number of people in the party")
    date_and_time: Optional[str] = Field(
        default=None,
        description=(
            "Exact date in YYYY-MM-DD format resolved from today's date. "
            "e.g. if today is Monday 2026-05-18 and user says 'this Thursday', return '2026-05-21'"
        )
    )
    booking_type: Optional[str] = Field(
        default=None,
        description="Type of venue (restaurant, cinema, event, home_event, nightlife, etc.)"
    )
    venue_preferences: Optional[VenuePreferences] = Field(
        default=None, description="Optional nested venue preferences"
    )
    location_area: Optional[str] = Field(default=None, description="City or district preference")
    friend_names: Optional[List[str]] = Field(
        default=None, description="Names of people mentioned in the request"
    )
    time_flexibility: Optional[str] = Field(
        default=None, description="Whether the time is flexible or exact"
    )
    special_requests: Optional[str] = Field(
        default=None,
        description="Allergies, accessibility needs, dietary restrictions, dog, children"
    )
    occasion: Optional[str] = Field(
        default=None,
        description="Special occasion (birthday, anniversary, business dinner, etc.)"
    )