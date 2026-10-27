"""Deterministic, regex-based event extraction.

Good enough for tests and demos, and predictable. It splits the text into
candidate chunks (lines, then ``;`` / "also" / sentence breaks), keeps the
chunks that mention a date or time, and pulls fields out of each with
patterns. It will miss events that real prose describes in unusual ways;
that is what the Gemini extractor is for.
"""

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.sources.muse.extraction.base import Category, ExtractedEvent, Platform


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
KNOWN_CITIES = ("Chicago", "Evanston", "Oak Park", "Skokie", "Naperville", "Milwaukee")

URL_RE = re.compile(r"https?://[^\s<>()\[\]]+")
MONTH_DAY_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
WEEKDAY_RE = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)(?:day|s|sday|nesday|rsday|urday|r|rs)?\b\.?", re.I)
RELATIVE_RE = re.compile(r"\b(today|tonight|tomorrow|tmrw)\b", re.I)
TIME_12H_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", re.I)
TIME_24H_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
VENUE_RE = re.compile(
    r"(?:\bat\b|(?<!\S)@)\s+(?!\d{1,2}(?::\d{2})?\s*(?:am|pm)\b)(?!\d{1,2}:\d{2})"
    r"((?:The\s+)?[A-Z0-9][\w'&.\-]*(?:\s+(?:[A-Z0-9&][\w'&.\-]*|of|on|de))*)")
BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s*")
# Chat-style text often skips capitals, so any sentence end counts as a break.
SPLIT_RE = re.compile(r"\s*;\s*|\s+\balso\b\s+|\s+\boh and\b\s+|(?<=[.!?])\s+(?=\S)", re.I)
FILLER_RE = re.compile(r"^(?:also\s+|and\s+|so\s+|ok\s+so\s+|that\s+|the\s+|some\s+|a\s+)+", re.I)

CATEGORY_PATTERNS: list[tuple[Category, re.Pattern]] = [
    ("ai", re.compile(r"\b(ai|a\.i\.|llms?|machine learning|genai|gpt|computer vision|deep learning)\b", re.I)),
    ("music", re.compile(r"\b(concert|jazz|dj|band|bands|live music|festival|gig|orchestra|symphony|"
                         r"house|techno|open mic|album|tour|showcase|set)\b", re.I)),
    ("tech", re.compile(r"\b(tech|hackathon|hack|startup|developers?|coding|code|meetup|demo day|"
                        r"founders|open source|python|javascript|cloud|devs?)\b", re.I)),
]
PLATFORM_DOMAINS: list[tuple[Platform, re.Pattern]] = [
    ("instagram", re.compile(r"(instagram\.com|instagr\.am)", re.I)),
    ("threads", re.compile(r"threads\.(net|com)", re.I)),
    ("facebook", re.compile(r"(facebook\.com|fb\.me|fb\.com)", re.I)),
]
PLATFORM_WORDS: list[tuple[Platform, re.Pattern]] = [
    ("instagram", re.compile(r"\b(instagram|insta|ig)\b", re.I)),
    ("threads", re.compile(r"\bthreads\b", re.I)),
    ("facebook", re.compile(r"\b(facebook|fb)\b", re.I)),
]


class HeuristicEventExtractor:
    name = "heuristic"

    def __init__(self, timezone: str = "America/Chicago"):
        self.tz = ZoneInfo(timezone)

    def extract(self, text: str, *, today: date) -> list[ExtractedEvent]:
        message_platform = _platform_from_words(text)
        message_city = _city(text)
        events: list[ExtractedEvent] = []
        for chunk in _chunks(text):
            fields = self._fields(chunk, today)
            if fields is None:
                # A bare link right after an event belongs to that event.
                url = _first_url(chunk)
                if url and events and events[-1].source_url is None:
                    events[-1] = events[-1].model_copy(
                        update={"source_url": url, "source_platform": _platform_from_url(url)
                                or events[-1].source_platform})
                continue
            fields["source_platform"] = fields["source_platform"] or message_platform
            fields["city"] = fields["city"] or message_city
            try:
                events.append(ExtractedEvent(**fields))
            except ValidationError:
                continue  # e.g. no usable title; skip rather than store junk
        return events

    def _fields(self, chunk: str, today: date) -> dict | None:
        url = _first_url(chunk)
        body = URL_RE.sub(" ", chunk)
        day, day_span = _date(body, today)
        clock, clock_span = _time(body)
        if day is None and clock is None:
            return None
        venue = _venue(body)
        category = _category(body)
        if clock is None and venue is None and url is None and category == "other":
            return None  # a bare date word ("nothing new today") is not an event
        if day is None:
            day = today  # a time with no date ("7pm") most likely means today
        return {
            "title": _title(body, [s for s in (day_span, clock_span) if s]),
            "category": category,
            "start_date": day,
            "starts_at": datetime.combine(day, clock, tzinfo=self.tz) if clock else None,
            "venue": venue,
            "city": _city(body),
            "source_platform": (_platform_from_url(url) if url else None) or _platform_from_words(body),
            "source_url": url,
        }


def _chunks(text: str) -> list[str]:
    chunks = []
    for line in text.splitlines():
        line = BULLET_RE.sub("", line).strip()
        if not line or line.endswith(":"):
            continue  # headers such as "Here are the events Alberto saved:"
        chunks.extend(piece.strip() for piece in SPLIT_RE.split(line) if piece and piece.strip())
    return chunks


def _first_url(text: str) -> str | None:
    match = URL_RE.search(text)
    return match.group(0).rstrip(".,!?;:'\"") if match else None


def _date(text: str, today: date) -> tuple[date | None, tuple[int, int] | None]:
    if match := ISO_DATE_RE.search(text):
        try:
            return date(int(match[1]), int(match[2]), int(match[3])), match.span()
        except ValueError:
            pass
    if match := MONTH_DAY_RE.search(text):
        if parsed := _upcoming(today, MONTHS[match[1][:3].lower()], int(match[2])):
            return parsed, match.span()
    if match := NUMERIC_DATE_RE.search(text):
        year = int(match[3]) if match[3] else None
        if year is not None and year < 100:
            year += 2000
        try:
            parsed = date(year, int(match[1]), int(match[2])) if year else _upcoming(today, int(match[1]), int(match[2]))
        except ValueError:
            parsed = None
        if parsed:
            return parsed, match.span()
    if match := RELATIVE_RE.search(text):
        offset = 1 if match[1].lower() in ("tomorrow", "tmrw") else 0
        return today + timedelta(days=offset), match.span()
    if match := WEEKDAY_RE.search(text):
        ahead = (WEEKDAYS[match[1][:3].lower()] - today.weekday()) % 7
        return today + timedelta(days=ahead), match.span()
    return None, None


def _upcoming(today: date, month: int, day: int) -> date | None:
    """Month/day without a year: this year, or next year if it's well in the past."""
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        return None
    if candidate < today - timedelta(days=60):
        candidate = candidate.replace(year=today.year + 1)
    return candidate


def _time(text: str) -> tuple[time | None, tuple[int, int] | None]:
    if match := TIME_12H_RE.search(text):
        hour, minute = int(match[1]), int(match[2] or 0)
        if 1 <= hour <= 12 and minute < 60:
            pm = match[3].lower().startswith("p")
            return time(hour % 12 + (12 if pm else 0), minute), match.span()
    if match := TIME_24H_RE.search(text):
        return time(int(match[1]), int(match[2])), match.span()
    if match := re.search(r"\bnoon\b", text, re.I):
        return time(12, 0), match.span()
    return None, None


def _venue(text: str) -> str | None:
    match = VENUE_RE.search(text)
    if not match:
        return None
    venue = match[1].strip(" .,-")
    for city in KNOWN_CITIES:  # "at The Hideout Chicago" -> venue "The Hideout"
        if venue.endswith(" " + city):
            venue = venue[: -len(city) - 1]
    words = venue.split()
    while words and (WEEKDAY_RE.fullmatch(words[-1]) or MONTH_DAY_RE.fullmatch(words[-1])):
        words.pop()
    return " ".join(words) or None


def _city(text: str) -> str | None:
    for city in KNOWN_CITIES:
        if re.search(rf"\b{re.escape(city)}\b", text, re.I):
            return city
    return None


def _category(text: str) -> Category:
    for category, pattern in CATEGORY_PATTERNS:
        if pattern.search(text):
            return category
    return "other"


def _platform_from_url(url: str) -> Platform | None:
    for platform, pattern in PLATFORM_DOMAINS:
        if pattern.search(url):
            return platform
    return None


def _platform_from_words(text: str) -> Platform | None:
    for platform, pattern in PLATFORM_WORDS:
        if pattern.search(text):
            return platform
    return None


def _title(text: str, spans: list[tuple[int, int]]) -> str:
    """The text before the first venue, date, time, or separator."""
    cut = len(text)
    for start, _ in spans:
        cut = min(cut, start)
    for separator in (" at ", " @ ", " - ", " — ", " – ", " on ", "(", ",", " link"):
        index = text.lower().find(separator)
        if index > 0:
            cut = min(cut, index)
    title = FILLER_RE.sub("", text[:cut]).strip(" .,:;!?-\"'“”")
    if len(title) < 3:
        title = FILLER_RE.sub("", text).strip(" .,:;!?-")[:80]
    return title[:1].upper() + title[1:]
