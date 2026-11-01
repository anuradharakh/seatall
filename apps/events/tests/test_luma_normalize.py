"""normalize.py against real Luma results recorded by scripts/capture.py (offline)."""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.types import TextContent

from app.sources.luma.errors import LumaToolError
from app.sources.luma.normalize import normalize_event, parse_result, select, to_search_result

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 10, 21, tzinfo=timezone.utc)          # when the fixtures were captured
AFTER, BEFORE = NOW, datetime(2026, 11, 5, tzinfo=timezone.utc)


def result(text: str, is_error: bool = False):
    """Stand-in for fastmcp's CallToolResult."""
    return SimpleNamespace(is_error=is_error, content=[TextContent(type="text", text=text)])


def fixture(name: str):
    saved = json.loads((FIXTURES / f"luma_search_{name}.json").read_text(encoding="utf-8"))
    return result(saved["content"][0]["text"], saved["is_error"])


def raw_entries(name: str) -> list[dict]:
    return parse_result(fixture(name))[1]


def events(name: str):
    return [normalize_event(raw) for raw in raw_entries(name)]


def one(name: str, **match):
    found = [e for e in events(name) if all(getattr(e, k) == v for k, v in match.items())]
    assert len(found) == 1, found
    return found[0]


# --- parsing the real fixtures ---------------------------------------------

@pytest.mark.parametrize("name,count", [("food", 10), ("jazz", 3), ("tech", 10)])
def test_every_captured_event_normalizes(name, count):
    resolved, entries = parse_result(fixture(name))
    assert resolved == "Chicago, IL, USA"
    assert len(entries) == count
    assert all(e is not None and e.source == "luma" for e in events(name))


def test_shown_address_keeps_venue_coordinates_and_google_place_id():
    e = one("jazz", event_id="evt-kOMj2YMN7HUirpl")
    assert e.venue_name == "Parallel Play"
    assert e.address == "Parallel Play, 825 N California Ave, Chicago, IL 60622, USA"
    assert not e.address_hidden
    assert (e.lat, e.lng) == (41.8965058, -87.6964375)
    assert e.google_place_id == "ChIJRSGAJXgtDogRpPLKeJyO4Vk"
    assert e.neighborhood == "West Town"
    assert (e.price_cents, e.currency, e.price_text, e.is_free) == (2000, "usd", "$20", False)
    assert e.start_at == datetime(2026, 10, 25, 21, 0, tzinfo=timezone.utc)
    assert e.timezone == "America/Chicago"
    assert e.url == "https://luma.com/58oznruc"
    assert e.hosts == ["Parallel Play", "Spoonerism", "Manal (RAATKIRANI)"]


def test_obfuscated_address_stays_hidden():
    e = one("jazz", title="Tere Bin Kathak Session")
    assert e.address_hidden
    assert e.address is None and e.venue_name is None
    assert e.lat is None and e.lng is None and e.google_place_id is None
    assert (e.city, e.neighborhood) == ("Chicago", "Goose Island")
    assert e.sold_out is True and e.spots_remaining == 0
    assert e.is_free is False and e.price_text is None     # price unknown, not free


def test_bare_street_is_not_a_venue_name():
    e = next(e for e in events("food") if (e.address or "").startswith("8509 S Ashland Ave"))
    assert e.venue_name is None
    assert e.address == "8509 S Ashland Ave, Chicago, IL 60620, USA"


def test_pay_what_you_want_price():
    e = next(e for e in events("food") if (e.venue_name or "").startswith("Pilsen Arts"))
    assert e.price_text == "$5 (pay what you want)"
    assert e.price_cents == 500


def test_free_event():
    e = next(e for e in events("food") if e.venue_name == "Clandestino - Cocktail Social Club")
    assert e.is_free is True and e.price_text == "Free" and e.price_cents is None


def test_approval_required_is_kept():
    assert any(e.approval_required for e in events("tech"))
    assert any(e.approval_required is False for e in events("tech"))


# --- select ----------------------------------------------------------------

def test_select_sorts_by_start_and_caps_at_ten():
    picked = select(events("tech"), after=AFTER, before=BEFORE, now=NOW, limit=50)
    assert len(picked) == 10
    assert [e.start_at for e in picked] == sorted(e.start_at for e in picked)
    assert len(select(events("tech"), after=AFTER, before=BEFORE, now=NOW, limit=3)) == 3


def test_select_keeps_only_the_window():
    cut = datetime(2026, 10, 25, tzinfo=timezone.utc)
    picked = select(events("tech"), after=AFTER, before=cut, now=NOW)
    assert picked and all(AFTER <= e.start_at < cut for e in picked)
    later = select(events("tech"), after=cut, before=BEFORE, now=NOW)
    assert len(picked) + len(later) == 10


def test_select_drops_past_events_and_duplicates():
    first = events("jazz")[0]
    past = first.model_copy(update={"event_id": "evt-past", "start_at": datetime(2026, 10, 1, tzinfo=timezone.utc)})
    picked = select([first, first, past], after=datetime(2026, 9, 1, tzinfo=timezone.utc),
                    before=BEFORE, now=NOW)
    assert [e.event_id for e in picked] == [first.event_id]


def test_recurring_events_are_not_duplicates():
    picked = select(events("tech"), after=AFTER, before=BEFORE, now=NOW)
    assert sum("1 Million Cups" in e.title for e in picked) == 3


def test_to_search_result_chains_everything():
    out = to_search_result(fixture("jazz"), after=AFTER, before=BEFORE, now=NOW)
    assert out.resolved_location == "Chicago, IL, USA"
    assert [e.title for e in out.events][0].startswith("Spoonerism")
    json.loads(out.model_dump_json())    # serializable as the plan_options snapshot


# --- bad input -------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    result("Unauthorized", is_error=True),
    result("not json"),
    result(json.dumps({"resolved_location": None})),
    SimpleNamespace(is_error=False, content=[]),
])
def test_unreadable_results_raise(bad):
    with pytest.raises(LumaToolError):
        parse_result(bad)


def test_entry_without_url_or_with_bad_time_is_skipped():
    raw = raw_entries("jazz")[0]
    assert normalize_event({**raw, "url": None}) is None
    assert normalize_event({**raw, "start_at": "someday"}) is None
    assert normalize_event("not a dict") is None


def test_online_event_without_geo_has_no_location():
    raw = {**raw_entries("jazz")[0], "location_type": "online", "geo_address_info": None}
    e = normalize_event(raw)
    assert e.location_type == "online"
    assert not e.address_hidden
    assert all(getattr(e, f) is None for f in
               ("venue_name", "address", "neighborhood", "city", "region", "lat", "lng", "google_place_id"))
