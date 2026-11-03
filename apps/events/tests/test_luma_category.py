"""How a Luma event gets its category (Luma has none): work events go, then the title, then the most specific query.
The labelled set (tests/fixtures/luma_category_labels.json, the first live run) keeps the rules from getting worse."""

import pytest

from app.category_report import report
from app.sources.luma import luma_category


@pytest.mark.parametrize("title, hosts, calendar, queries", [
    ("Kellogg VC, Founder, and Operator Fall Alumni Happy Hour", ["Percy Sukavut"], "Personal", ["run club"]),
    ("Finance Leaders Dinner | Chicago", ["laura"], "Personal", ["art", "food", "wine"]),
    ("Exhibit night", ["VAST Data"], "NOMAD STARTUP & INVESTOR EVENTS", ["art"]),                  # the calendar says it
    ("Chicago AI Forge: Breakfast & Build", [], None, ["run club"]),
    ("Billiards and Brews", ["Bits In Bio"], "Personal", ["run club", "tech", "wellness", "wine"]),  # found by tech once
])
def test_work_events_are_other_so_the_scope_filter_drops_them(title, hosts, calendar, queries):
    assert luma_category(title, hosts, calendar, queries) == "other"


def test_the_title_wins_over_the_query_and_the_most_specific_query_over_the_alphabet():
    assert luma_category("5TH ANNUAL TURKEY TROT", ["The Garage Chicago"], None, ["food", "run club"]) == "sports"
    assert luma_category("I Saw The TV Glow Film Discussion", [], None, ["film", "run club"]) == "arts_culture"
    assert luma_category("Kpop Club Night in Chicago", [], None, ["dance party", "live music", "run club"]) == "music"
    assert luma_category("Books & Bottles", [], None, ["wine"]) == "food_drink"


def test_wellness_alone_names_no_category_and_run_clubs_are_get_togethers():
    assert luma_category("Clarity Breathwork: Silence", [], None, ["wellness"]) == "other"
    assert luma_category("Gonzalez Group 5K Run Walk", [], None, ["live music", "run club", "wellness"]) == "sports"
    assert luma_category("Chicago Sprint Club", [], None, ["run club"]) == "social"


def test_the_labelled_set_stays_at_least_this_good():
    out = report()
    assert out["events"] == 72
    assert out["right"] >= 56                       # 19 with the first-query-alphabetically rule (2026-11-02), 56 with these
    assert len(out["work_kept"]) <= 9 and len(out["good_dropped"]) <= 2
