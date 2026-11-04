"""The extraction interface and the validated event model every extractor returns.

The same model checks Muse's structured JSON (format v1, docs/events/MUSE_V2_PLAN.md): our categories, end time, address,
neighborhood, coordinates, price, image, summary and Muse's own id. Unknown fields are refused, so a misspelled one
shows up in the reply's invalid_events. The text extractor still fills only the original fields.
"""

from datetime import date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# Our categories (app.events.Category), plus the text extractor's old "tech" and "ai" (both mean: guess from the title).
Category = Literal["food_drink", "music", "comedy_theatre", "festival_celebration", "arts_culture", "family", "sports", "social",
                   "other", "tech", "ai"]
Platform = Literal["instagram", "threads", "facebook", "x", "luma", "eventbrite", "website", "other"]
PLATFORMS = set(Platform.__args__)


class ExtractedEvent(BaseModel):
    """One event, from Muse's JSON or found in free text. ``starts_at`` is set only when a time was given."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str | None = Field(default=None, min_length=1, max_length=200)     # Muse's own id: decides what a re-send is
    title: str = Field(min_length=2, max_length=200)
    category: Category = "other"
    start_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    venue: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    neighborhood: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    price_text: str | None = Field(default=None, max_length=200)
    is_free: bool | None = None
    summary: str | None = Field(default=None, max_length=2000)              # the event keeps the first 280 characters
    image_url: str | None = Field(default=None, max_length=2000)
    source_platform: Platform | None = None
    source_url: str | None = Field(default=None, max_length=2000)

    @field_validator("source_url", "image_url")
    @classmethod
    def http_url_only(cls, value: str | None, info) -> str | None:
        if value is not None and not value.lower().startswith(("http://", "https://")):
            raise ValueError(f"{info.field_name} must be an http(s) URL.")
        return value

    @field_validator("source_platform", mode="before")
    @classmethod
    def known_platform(cls, value):
        """Only a label on the card: a platform we don't list becomes "other" instead of refusing the event."""
        if isinstance(value, str) and value.strip().lower() not in PLATFORMS:
            return "other"
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def consistent_dates(self) -> "ExtractedEvent":
        if self.starts_at is not None:
            if self.starts_at.tzinfo is None:
                raise ValueError("starts_at must include a timezone.")
            if self.start_date is None:
                self.start_date = self.starts_at.date()
        if self.ends_at is not None and self.ends_at.tzinfo is None:
            raise ValueError("ends_at must include a timezone.")
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng go together: send both or neither.")
        return self


class EventExtractor(Protocol):
    name: str

    def extract(self, text: str, *, today: date) -> list[ExtractedEvent]:
        """Find events in ``text``. ``today`` anchors relative dates like "fri"."""
        ...


class ExtractionError(Exception):
    """The extractor could not process the text (for example, the LLM call failed)."""
