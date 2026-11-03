"""The Event every provider maps into, and the cleaning helpers they share.

Providers never write SQL: they build `Event`s (invalid ones raise `ValueError`, the adapter drops them).
Text from the web is untrusted, so it is unescaped, stripped of markup, collapsed and capped here, and only
`https` links survive.
"""

import html
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

Category = Literal["food_drink", "music", "comedy_theatre", "festival_celebration", "arts_culture", "family", "sports", "social", "other"]
Confidence = Literal["official", "corroborated", "unconfirmed"]
Source = Literal["grok", "seatgeek", "choose_chicago", "luma", "muse"]

_TAGS = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")

# First match wins; the words are lowercase substrings of a source's own category or title.
_CATEGORY_WORDS = (
    ("food_drink", ("food", "drink", "dining", "restaurant", "brunch", "tasting", "beer", "wine", "cocktail", "pop-up", "popup", "supper")),
    ("comedy_theatre", ("comedy", "theatre", "theater", "musical", "improv", "stand-up", "standup")),
    ("music", ("music", "concert", "jazz", "blues", "band", "dj ", "tour", "symphony", "opera", "live at", "festival of music")),
    ("social", ("meetup", "meet-up", "trivia", "game night", "board game", "run club", "block party", "mixer", "social club", "get-together", "get together", "happy hour", "karaoke", "open mic", "watch party", "bingo")),
    ("festival_celebration", ("festival", "fest", "celebration", "parade", "holiday", "market", "christkindl", "lights", "halloween", "diwali", "pride")),
    ("sports", ("sport", "5k", "run walk", "turkey trot", "padel", "pickleball", "game", "marathon", "bulls", "bears", "cubs", "blackhawks", "fire fc")),
    ("family", ("family", "kids", "children", "zoo")),
    ("arts_culture", ("art", "museum", "exhibit", "gallery", "film", "culture", "history", "tour of")),
)
# Short words that must start a word: "art" is in "startup" and "party", "band" in "husband", "game" in "endgame".
_WORD_START = {"art", "band", "game", "tour"}


def clean_text(value, limit: int) -> str | None:
    """Unescape HTML entities, drop tags, collapse whitespace, cap the length. None when nothing is left."""
    if value is None:
        return None
    text = html.unescape(_TAGS.sub(" ", html.unescape(str(value))))
    text = _SPACES.sub(" ", text).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


_TRACKING = ("utm_", "fbclid", "gclid", "mc_", "igshid")


def https_url(value) -> str | None:
    """The URL if it is a plain https link, else None (http, javascript:, data: and the like are dropped). Feeds send "&amp;"
    inside links and tracking parameters (utm_*, fbclid...): both are removed, so a link is short and the same every time."""
    text = html.unescape(str(value).strip()) if value else ""
    if not (text.lower().startswith("https://") and " " not in text and len(text) <= 2000):
        return None
    parts = urlsplit(text)
    keep = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith(_TRACKING)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(keep), parts.fragment))


def map_category(*labels) -> str:
    """Our category for a source's own labels (category names, title); `other` when nothing matches."""
    blob = " ".join(str(x).lower() for x in labels if x)
    for category, words in _CATEGORY_WORDS:
        if any(re.search(rf"\b{w}", blob) if w in _WORD_START else w in blob for w in words):
            return category
    return "other"


def _norm(text: str | None) -> str:
    ascii_text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return _SPACES.sub(" ", re.sub(r"[^a-z0-9]+", " ", ascii_text.lower())).strip()


def dedupe_key(title: str, venue: str | None, start_at: datetime, tz: str = "America/Chicago") -> str:
    """Same show, same place, same local day: one key, whatever the punctuation, case or time of day."""
    local_day = start_at.astimezone(ZoneInfo(tz)).date().isoformat()
    return f"{_norm(title)}|{_norm(venue)}|{local_day}"


class Event(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str
    category: Category = "other"
    start_at: datetime
    end_at: datetime | None = None
    all_day: bool = False
    timezone: str = "America/Chicago"
    venue_name: str | None = None
    address: str | None = None
    neighborhood: str | None = None
    lat: float | None = None
    lng: float | None = None
    price_text: str | None = None
    price_min_cents: int | None = None
    is_free: bool | None = None
    url: str
    image_url: str | None = None
    summary: str | None = None
    confidence: Confidence = "unconfirmed"
    series_key: str | None = None
    source: Source
    source_id: str
    source_url: str | None = None
    raw: dict = {}

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        cleaned = clean_text(v, 200)
        if not cleaned:
            raise ValueError("title is empty")
        return cleaned

    @field_validator("venue_name", "neighborhood", mode="before")
    @classmethod
    def _short(cls, v):
        return clean_text(v, 120)

    @field_validator("address", "price_text", mode="before")
    @classmethod
    def _medium(cls, v):
        return clean_text(v, 200)

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, v):
        return clean_text(v, 280)

    @field_validator("url", mode="before")
    @classmethod
    def _url(cls, v):
        link = https_url(v)
        if link is None:
            raise ValueError("url must be https")
        return link

    @field_validator("image_url", "source_url", mode="before")
    @classmethod
    def _optional_url(cls, v):
        return https_url(v)

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("datetimes must carry a time zone")
        return v

    @field_validator("price_min_cents")
    @classmethod
    def _price(cls, v):
        return v if v is None or v >= 0 else None

    @model_validator(mode="after")
    def _consistent(self):
        if (self.lat is None) != (self.lng is None) or (self.lat is not None and not (-90 <= self.lat <= 90 and -180 <= self.lng <= 180)):
            self.lat = self.lng = None
        if self.end_at is not None and self.end_at < self.start_at:
            self.end_at = None
        if not self.source_id:
            raise ValueError("source_id is required")
        return self

    @property
    def key(self) -> str:
        if self.series_key:                                          # a collapsed run keeps one row however its first day moves
            return f"series:{self.series_key}"
        return dedupe_key(self.title, self.venue_name, self.start_at, self.timezone)
