"""The fun-for-friends scope: what stays, what goes, and that every provider goes through it."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import ingest
from app.events import Event
from app.scope import reason_to_drop
from app.sources.base import Window

CHI = timezone(timedelta(hours=-6))


def make(title, category="music", venue=None):
    return Event(title=title, category=category, start_at=datetime(2026, 11, 7, 19, 0, tzinfo=CHI), venue_name=venue,
                 url="https://example.org/e", source="grok", source_id=title[:20])


@pytest.mark.parametrize("title", ["Dubbie & Friends", "Classic Rock Night", "Gnarls Barkley", "Christkindlmarket Chicago",
                                   "312 Comedy Festival", "Rallying Cry: A Punk Showcase"])
def test_fun_events_stay(title):
    assert reason_to_drop(make(title), "friends") is None


@pytest.mark.parametrize("title", ["10th International Pacing Symposium", "American Food Manufacturing Summit",
                                   "2nd Annual Conference in Bedside Medicine", "Music Industry Networking Mixer",
                                   "Sourdough Workshop", "Intro to Python class", "Youth Tutoring Night", "Town Hall on Zoning",
                                   "Sunday Worship", "Toddler play session", "Spring Job Fair", "Voter Rally"])
def test_professional_class_civic_and_kids_events_go_even_in_a_fun_category(title):
    assert reason_to_drop(make(title), "friends") == "professional, class or civic event"


@pytest.mark.parametrize("title", ["Startup Pitch Events Chicago: 5 Founders on Stage", "PACE Alumni Happy Hour",
                                   "West Town Best Town: A Chamber Leadership Academy Panel", "Oncology Dinner in Chicago",
                                   "The Future of AI in Customer Analytics", "Volunteer with SparkShop", "Loaf's co-work club",
                                   "Scripture & Sweat: Bible Study And Mat Workout", "Chicago Private Wealth & Tax Dinner"])
def test_work_events_go_too(title):
    assert reason_to_drop(make(title), "friends") == "professional, class or civic event"


@pytest.mark.parametrize("title", ["Ai Weiwei: Exhibition Opening", "Founders Brewing Tap Takeover", "Adventure Film Night",
                                   "Taxidermy Art Show"])
def test_look_alike_words_stay(title):
    assert reason_to_drop(make(title), "friends") is None


def test_get_togethers_stay_in_the_default_scope():
    assert reason_to_drop(make("Trivia night with free pizza", "social"), "friends") is None


def test_unclassifiable_and_family_events_are_dropped_by_default():
    assert "other" in reason_to_drop(make("Mystery thing", "other"), "friends")
    assert "family" in reason_to_drop(make("ZooLights", "family"), "friends")
    assert reason_to_drop(make("ZooLights", "family"), "friends_family") is None
    assert reason_to_drop(make("Mystery thing", "other"), "friends_family") is not None


def test_all_keeps_everything_and_the_mode_comes_from_the_environment(monkeypatch):
    assert reason_to_drop(make("Annual Conference", "other"), "all") is None
    monkeypatch.setenv("EVENTS_SCOPE", "all")
    assert reason_to_drop(make("Annual Conference", "other")) is None
    monkeypatch.setenv("EVENTS_SCOPE", "friends")
    assert reason_to_drop(make("Annual Conference")) is not None


def test_venue_names_count_too():
    assert reason_to_drop(make("Opening night", venue="Chicago Conference Center"), "friends") is not None


class FakeAdapter:
    name = "grok"
    table = "grok_events"
    last_cost_usd = None

    def landing_row(self, item, event):
        return {"event_id": event.source_id, "title": event.title, "start_at": event.start_at, "url": event.url, "raw": item}

    def fetch(self, window):
        return [{"t": "Dubbie & Friends", "c": "music"}, {"t": "Rail Policy Summit", "c": "other"}, {"t": "Pacing Symposium", "c": "music"},
                {"t": "ZooLights", "c": "family"}]

    def normalize(self, item, window):
        return make(item["t"], item["c"])


def test_ingest_applies_the_scope_to_every_provider_and_reports_it(events_db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    monkeypatch.delenv("EVENTS_SCOPE", raising=False)
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    result = ingest.run(events_db, FakeAdapter(), Window(date(2026, 11, 1), date(2026, 11, 30)), today=date(2026, 10, 19))
    assert (result["fetched"], result["inserted"], result["out_of_scope"], result["dropped"]) == (4, 1, 3, 0)
    with events_db.connect() as c:
        assert c.execute(text("SELECT title FROM events.seatall_events")).scalars().all() == ["Dubbie & Friends"]
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def at(title, lat, lng):
    return Event(title=title, category="music", start_at=datetime(2026, 11, 7, 19, 0, tzinfo=CHI), lat=lat, lng=lng,
                 url="https://example.org/e", source="grok", source_id=title)


def test_only_the_chicago_area_within_30_miles_is_kept(monkeypatch):
    monkeypatch.delenv("EVENTS_RADIUS_MILES", raising=False)
    assert reason_to_drop(at("Loop show", 41.8819, -87.6278), "friends") is None
    assert reason_to_drop(at("Evanston show", 42.0451, -87.6877), "friends") is None            # about 12 miles
    assert reason_to_drop(at("Naperville show", 41.7508, -88.1535), "friends") is None           # about 28 miles
    assert "outside the Chicago area" in reason_to_drop(at("Joliet show", 41.5250, -88.0817), "friends")     # about 34 miles
    assert "outside the Chicago area" in reason_to_drop(at("Milwaukee show", 43.0389, -87.9065), "friends")
    assert "outside the Chicago area" in reason_to_drop(at("Milwaukee show", 43.0389, -87.9065), "all")      # geography applies in every mode


def test_events_without_coordinates_are_kept_and_the_radius_can_change(monkeypatch):
    assert reason_to_drop(at("No place", None, None), "friends") is None
    monkeypatch.setenv("EVENTS_RADIUS_MILES", "20")
    assert "outside" in reason_to_drop(at("Naperville show", 41.7508, -88.1535), "friends")
    monkeypatch.setenv("EVENTS_RADIUS_MILES", "0")
    assert reason_to_drop(at("Milwaukee show", 43.0389, -87.9065), "friends") is None
