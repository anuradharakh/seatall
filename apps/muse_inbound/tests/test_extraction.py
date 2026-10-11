import json
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app import mock_muse
from app.extraction import ExtractionError
from app.extraction.gemini import GeminiEventExtractor
from app.extraction.heuristic import HeuristicEventExtractor


TODAY = date(2026, 10, 10)  # a Saturday
CHICAGO = ZoneInfo("America/Chicago")
extractor = HeuristicEventExtractor()


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=CHICAGO)


def test_tidy_message():
    events = extractor.extract(mock_muse.tidy_message("Alberto", TODAY), today=TODAY)

    assert [(e.title, e.category, e.starts_at, e.venue, e.source_platform) for e in events] == [
        ("AI Builders Night: Shipping LLM Agents", "ai", at(15, 18, 30), "West Loop Innovation Hub", "instagram"),
        ("Open Source Saturday Hack Session", "tech", at(19, 11), "Hyde Park Tech Commons", "threads"),
        ("Late Set: Chicago House Revival", "music", at(13, 22), "Pilsen Sound Lab", "instagram"),
        ("Indie Showcase: Four Local Bands", "music", at(22, 20), "Lakeview Music Room", "instagram"),
    ]
    assert events[0].city == "Chicago"
    assert events[0].source_url == "https://www.instagram.com/p/MOCKa1b2c3/"
    assert events[2].source_url is None  # no link given; platform comes from the header


def test_messy_message():
    events = extractor.extract(mock_muse.messy_message("Alberto", TODAY), today=TODAY)
    by_title = {e.title: e for e in events}

    assert list(by_title) == ["Ai meetup thing", "Jazz night", "Big hackathon", "DJ set"]

    meetup = by_title["Ai meetup thing"]
    assert (meetup.category, meetup.venue, meetup.starts_at) == ("ai", "1871", at(15, 18, 30))
    assert meetup.source_url == "https://instagr.am/p/XyZ123"  # link was on its own line
    assert meetup.source_platform == "instagram"

    jazz = by_title["Jazz night"]
    assert (jazz.category, jazz.venue, jazz.source_platform) == ("music", "Green Mill", "threads")
    assert jazz.start_date == date(2026, 10, 16) and jazz.starts_at is None  # "9ish" is not a time

    hackathon = by_title["Big hackathon"]
    assert (hackathon.category, hackathon.start_date, hackathon.venue) == ("tech", date(2026, 10, 25), None)

    dj = by_title["DJ set"]
    assert (dj.category, dj.venue, dj.starts_at, dj.source_platform) == ("music", "Smartbar", at(10, 23), "threads")


def test_text_without_events_yields_nothing():
    assert extractor.extract("Hi! Just checking in, nothing new today.", today=TODAY) == []


def fake_gemini(payload):
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        if isinstance(payload, Exception):
            raise payload
        return SimpleNamespace(text=json.dumps(payload))

    return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), calls


def test_gemini_extractor_validates_and_converts_output():
    client, calls = fake_gemini([
        {"title": "AI Builders Night", "category": "ai", "start_date": "2026-10-15", "start_time": "18:30",
         "venue": "West Loop Innovation Hub", "city": "Chicago", "source_platform": "instagram",
         "source_url": "https://www.instagram.com/p/abc/"},
        {"title": "Jazz night", "category": "music", "start_date": "2026-10-16", "start_time": None},
        {"title": "Bad link", "category": "other", "source_url": "javascript:alert(1)"},  # dropped
        {"title": "Bad time", "category": "tech", "start_date": "2026-10-16", "start_time": "25:99"},  # dropped
    ])
    events = GeminiEventExtractor(client=client, model="test-model").extract("some text", today=TODAY)

    assert [(e.title, e.starts_at, e.start_date) for e in events] == [
        ("AI Builders Night", at(15, 18, 30), date(2026, 10, 15)),
        ("Jazz night", None, date(2026, 10, 16)),
    ]
    assert calls[0]["model"] == "test-model"
    assert calls[0]["config"]["response_mime_type"] == "application/json"
    assert "<<<\nsome text\n>>>" in calls[0]["contents"]


def test_gemini_failures_become_extraction_errors():
    client, _ = fake_gemini(RuntimeError("quota exceeded"))
    with pytest.raises(ExtractionError):
        GeminiEventExtractor(client=client).extract("text", today=TODAY)
