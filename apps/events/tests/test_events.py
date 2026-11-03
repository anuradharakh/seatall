"""The Event model and the cleaning helpers (no database, no network)."""

from datetime import datetime, timedelta, timezone

import pytest

from app.events import Event, clean_text, dedupe_key, https_url, map_category

CHI = timezone(timedelta(hours=-6))
START = datetime(2026, 11, 7, 19, 30, tzinfo=CHI)


def make(**over):
    base = dict(title="Jazz Night", start_at=START, url="https://venue.example/jazz", source="grok", source_id="g1")
    return Event(**{**base, **over})


def test_clean_text_unescapes_strips_markup_collapses_and_caps():
    assert clean_text("Chicago&#8217;s <b>First</b>   Lady &amp; Co", 100) == "Chicago’s First Lady & Co"
    assert clean_text("&lt;script&gt;alert(1)&lt;/script&gt;Hello", 100) == "alert(1) Hello"      # double-escaped markup too
    assert clean_text("x" * 50, 10) == "xxxxxxxxx…" and len(clean_text("x" * 50, 10)) == 10
    assert clean_text("   <i></i>  ", 10) is None and clean_text(None, 10) is None


def test_only_plain_https_links_survive():
    assert https_url("https://a.example/x") == "https://a.example/x"
    for bad in ("http://a.example", "javascript:alert(1)", "data:text/html,hi", "//a.example", "https://a b.example", "", None):
        assert https_url(bad) is None


def test_categories_map_from_a_sources_own_words():
    assert map_category("Food & Drink") == "food_drink"
    assert map_category("Live Music", "Trippie Redd Tour") == "music"
    assert map_category("Comedy Festival") == "comedy_theatre"            # comedy beats the generic "festival"
    assert map_category("Holiday Market") == "festival_celebration"
    assert map_category("Zoo Brews") == "family" and map_category("???") == "other"
    assert map_category("Tuesday Trivia Night") == "social" and map_category("Wicker Park Run Club") == "social"
    assert map_category("Startup Party") == "other" and map_category("Artists at Night") == "arts_culture"   # "art" starts a word
    assert map_category("Turkey Trot 5K") == "sports" and map_category("JT Bingo Bash") == "social"


def test_dedupe_key_ignores_punctuation_case_and_time_of_day_but_not_day_or_venue():
    a = dedupe_key("Jazz Night!", "Green Mill", START)
    assert a == dedupe_key("jazz  night", "GREEN MILL", START.replace(hour=21))
    assert a != dedupe_key("Jazz Night", "Green Mill", START + timedelta(days=1))
    assert a != dedupe_key("Jazz Night", "Other Club", START)
    late = datetime(2026, 11, 8, 3, 0, tzinfo=timezone.utc)               # 9 pm on Nov 7 in Chicago
    assert dedupe_key("Jazz Night", "Green Mill", late).endswith("2026-11-07")


def test_event_is_cleaned_on_the_way_in():
    e = make(title="  Jazz &amp; <b>Blues</b> ", summary="s" * 400, venue_name="Green&nbsp;Mill", image_url="http://x.example/a.jpg")
    assert e.title == "Jazz & Blues" and len(e.summary) == 280 and e.venue_name == "Green Mill" and e.image_url is None


def test_event_rejects_what_it_must():
    for bad in ({"title": "  "}, {"url": "http://plain.example"}, {"start_at": datetime(2026, 11, 7, 19, 0)},
                {"category": "conference"}, {"source": "twitter"}, {"source_id": ""}):
        with pytest.raises(ValueError):
            make(**bad)


def test_event_repairs_inconsistent_extras_instead_of_failing():
    assert make(lat=41.9).lat is None and make(lat=41.9, lng=-87.6).lat == 41.9
    assert make(lat=95, lng=-87.6).lat is None
    assert make(end_at=START - timedelta(hours=1)).end_at is None
    assert make(price_min_cents=-5).price_min_cents is None


def test_a_link_with_html_entities_is_unescaped():
    assert https_url("https://www.lpzoo.org/event/fall-fest/?id=7&amp;day=sun") == "https://www.lpzoo.org/event/fall-fest/?id=7&day=sun"


def test_tracking_parameters_are_removed_from_links_and_real_ones_kept():
    assert https_url("https://www.lpzoo.org/event/fall-fest/?utm_source=choose+chicago&utm_medium=x&id=7") == "https://www.lpzoo.org/event/fall-fest/?id=7"
    assert https_url("https://example.com/e?fbclid=abc") == "https://example.com/e"
    assert https_url("https://example.com/a/b?x=1#top") == "https://example.com/a/b?x=1#top"
