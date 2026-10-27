from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class LumaEvent(BaseModel):
    """One public Luma event, as SeatAll stores it (the plan_options snapshot for source='luma').

    Fields Luma didn't give are None, never guessed. Times are UTC; `timezone` is the event's own.
    """

    model_config = ConfigDict(extra="forbid")

    source: Literal["luma"] = "luma"
    event_id: str                       # Luma api_id, "evt-…"
    title: str
    url: str
    cover_url: str | None = None
    start_at: datetime
    end_at: datetime | None = None
    timezone: str | None = None
    location_type: str | None = None    # "offline" | "online"
    venue_name: str | None = None
    address: str | None = None          # only when Luma shows it
    address_hidden: bool = False        # Luma shows the address only after registering
    neighborhood: str | None = None
    city: str | None = None
    region: str | None = None
    lat: float | None = None
    lng: float | None = None
    google_place_id: str | None = None
    hosts: list[str] = []
    guest_count: int | None = None
    is_free: bool | None = None
    price_cents: int | None = None
    currency: str | None = None
    price_text: str | None = None       # "Free", "$20", "$5 (pay what you want)"; None if unknown
    sold_out: bool | None = None
    spots_remaining: int | None = None
    approval_required: bool | None = None


class SearchResult(BaseModel):
    resolved_location: str | None = None    # how Luma read the place, e.g. "Chicago, IL, USA"
    events: list[LumaEvent]
