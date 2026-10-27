"""The extraction interface and the validated event model every extractor returns."""

from datetime import date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Category = Literal["tech", "ai", "music", "other"]
Platform = Literal["instagram", "threads", "facebook", "other"]


class ExtractedEvent(BaseModel):
    """One event found in free text. ``starts_at`` is set only when a time was given."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=200)
    category: Category = "other"
    start_date: date | None = None
    starts_at: datetime | None = None
    venue: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    source_platform: Platform | None = None
    source_url: str | None = Field(default=None, max_length=2000)

    @field_validator("source_url")
    @classmethod
    def http_url_only(cls, value: str | None) -> str | None:
        if value is not None and not value.lower().startswith(("http://", "https://")):
            raise ValueError("source_url must be an http(s) URL.")
        return value

    @model_validator(mode="after")
    def consistent_dates(self) -> "ExtractedEvent":
        if self.starts_at is not None:
            if self.starts_at.tzinfo is None:
                raise ValueError("starts_at must include a timezone.")
            if self.start_date is None:
                self.start_date = self.starts_at.date()
        return self


class EventExtractor(Protocol):
    name: str

    def extract(self, text: str, *, today: date) -> list[ExtractedEvent]:
        """Find events in ``text``. ``today`` anchors relative dates like "fri"."""
        ...


class ExtractionError(Exception):
    """The extractor could not process the text (for example, the LLM call failed)."""
