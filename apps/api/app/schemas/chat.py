from pydantic import BaseModel, Field
from typing import Optional, List


# ── API Request / Response ────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    group_id: str = "demo_group"
    user_id: str = "user_001"
    message: str
    # The IANA timezone of the device sending this message (e.g. "America/New_York").
    # Decides what "today"/"tomorrow"/"next Thursday" mean for THIS user — someone
    # planning a Chicago dinner from Florida has their own calendar date. Optional:
    # an older client that omits it falls back to the venue's zone.
    user_timezone: Optional[str] = None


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


class GuestPreference(BaseModel):
    """Preferences the user states in chat about a specific named person (used for
    people who aren't on SeatAll, so we can still factor them into a plan)."""
    name: str = Field(description="The person's name, exactly as the user referred to them")
    cuisines: Optional[List[str]] = Field(default=None, description="Cuisines this person likes")
    dietary: Optional[List[str]] = Field(
        default=None, description="Dietary needs (vegetarian, vegan, halal, gluten-free, etc.)"
    )
    avoid: Optional[List[str]] = Field(default=None, description="Foods/things this person avoids")
    budget_per_person: Optional[int] = Field(
        default=None, description="Their rough budget per person in USD, if stated"
    )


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
    time_of_day: Optional[str] = Field(
        default=None,
        description=(
            "The time they want to go, separate from the date: a clock time like "
            "'19:00', a part of day like 'evening'/'lunch', or a window like '7-9pm'. "
            "Null if the user only gave a day with no time."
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
    guest_preferences: Optional[List[GuestPreference]] = Field(
        default=None,
        description=(
            "For any named person the user states preferences about (e.g. "
            "'Jordan is vegan and likes Thai'), capture those here. Only include "
            "people whose preferences were explicitly mentioned."
        ),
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