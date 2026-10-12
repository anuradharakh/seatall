"""Traffic camera lookup with a faked ArcGIS answer (no network)."""

import pytest
import requests

from app.services import street_cams

SNAP = "https://cctv.travelmidwest.com/snapshots/{}.jpg"


def feature(label, x, y, age="3", too_old="false", snap=None):
    return {"attributes": {"CameraLocation": label, "x": x, "y": y, "AgeInMinutes": age, "TooOld": too_old,
                           "SnapShot": snap or SNAP.format(label.replace(" ", "_"))}}


class Reply:
    def __init__(self, features=None, error=None):
        self._features, self._error = features, error

    def raise_for_status(self):
        if self._error:
            raise self._error

    def json(self):
        return {"features": self._features}


@pytest.fixture(autouse=True)
def clean_cache():
    street_cams._cache.clear()
    yield
    street_cams._cache.clear()


def test_nearest_fresh_cameras_first_and_capped(monkeypatch):
    feats = [feature("Far", -87.64, 41.90), feature("Near", -87.6331, 41.8897), feature("Mid", -87.635, 41.891),
             feature("Old", -87.6330, 41.8896, too_old="true"), feature("Farther", -87.70, 41.89)]
    monkeypatch.setattr(street_cams.requests, "get", lambda *a, **k: Reply(feats))
    cams = street_cams.cameras_near(41.8896, -87.6330)
    assert [c["label"] for c in cams] == ["Near", "Mid", "Far"]      # Old is dropped, three at most
    assert cams[0]["distance_m"] < cams[1]["distance_m"] and cams[0]["age_min"] == 3


def test_odd_or_foreign_snapshots_and_bad_rows_are_dropped(monkeypatch):
    feats = [feature("Plain http", -87.63, 41.89, snap="http://cctv.travelmidwest.com/a.jpg"),
             feature("Other host", -87.63, 41.89, snap="https://evil.example.com/a.jpg"),
             feature("Not a jpg", -87.63, 41.89, snap="https://cctv.travelmidwest.com/a.html"),
             feature("No age", -87.63, 41.89, age=None), feature("Good", -87.63, 41.89)]
    monkeypatch.setattr(street_cams.requests, "get", lambda *a, **k: Reply(feats))
    assert [c["label"] for c in street_cams.cameras_near(41.8896, -87.6330)] == ["Good"]


def test_failures_and_missing_coordinates_give_nothing(monkeypatch):
    def boom(*a, **k):
        raise requests.Timeout("slow")
    monkeypatch.setattr(street_cams.requests, "get", boom)
    assert street_cams.cameras_near(41.8896, -87.6330) == []
    assert street_cams.cameras_near(None, None) == []


def test_answers_are_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(street_cams.requests, "get", lambda *a, **k: calls.append(1) or Reply([feature("Good", -87.63, 41.89)]))
    street_cams.cameras_near(41.8896, -87.6330)
    street_cams.cameras_near(41.8896, -87.6330)
    assert len(calls) == 1


def test_only_camera_host_jpegs_are_fetched(monkeypatch):
    monkeypatch.setattr(street_cams.requests, "get", lambda *a, **k: pytest.fail("must not fetch"))
    for url in ("https://evil.example.com/a.jpg", "http://cctv.travelmidwest.com/a.jpg", "file:///etc/passwd",
                "https://cctv.travelmidwest.com/a.html"):
        assert street_cams.fetch_image(url) is None


def test_venues_are_tagged_with_nearby_camera_counts(monkeypatch):
    cams = {41.89: [1, 2], 41.95: []}
    monkeypatch.setattr(street_cams, "cameras_near", lambda lat, lng: cams.get(lat, []))
    tagged = street_cams.tag_venues([{"name": "A", "lat": 41.89, "lng": -87.6}, {"name": "B", "lat": 41.95, "lng": -87.7},
                                     {"name": "C"}])
    assert [(v["name"], v["live_cams"]) for v in tagged] == [("A", 2), ("B", 0), ("C", 0)]
    assert street_cams.tag_venues([]) == []


def test_live_camera_search_puts_venues_with_cameras_first_or_says_none(monkeypatch):
    from app.agents import tools
    venues = [{"place_id": f"p{i}", "name": f"V{i}", "lat": 41.0 + i, "lng": -87.0} for i in range(6)]
    seen = {}

    class FakePlaces:
        def search_restaurants(self, query, city, max_results):
            seen.update(city=city, max=max_results)
            return venues

    monkeypatch.setattr(tools, "_places", FakePlaces())
    monkeypatch.setattr(street_cams, "cameras_near", lambda lat, lng: [1] if lat in (42.0, 44.0) else [])
    out = tools.search_restaurants.func(cuisine="thai", live_cameras=True)
    assert seen["city"] == "the Loop, Chicago" and seen["max"] == 15
    assert [v["name"] for v in out["venues"]] == ["V1", "V3"] and out["note"] is None

    monkeypatch.setattr(street_cams, "cameras_near", lambda lat, lng: [])
    out = tools.search_restaurants.func(cuisine="thai", live_cameras=True)
    assert len(out["venues"]) == 5 and "None of these places" in out["note"]

    out = tools.search_restaurants.func(cuisine="thai")          # a normal search stays citywide, only tagged
    assert seen["city"] == "Chicago" and seen["max"] == 5 and all("live_cams" in v for v in out["venues"])


def test_reply_gets_a_tappable_live_camera_line_for_named_venues_only():
    from app.chat.agent_runner import cams_line
    places = [{"name": "Avli on The Park", "option_id": "o1", "live_cams": 3},
              {"name": "Quiet Spot", "option_id": "o2", "live_cams": 0},
              {"name": "Athena", "option_id": "o3", "live_cams": 2}]
    line = cams_line(places, "p1", "Avli on The Park has 3 live cameras nearby, Quiet Spot does not.")
    assert line == "\n\n📷 Live cameras: [Avli on The Park](seatall://cams/p1/o1)"       # named and has cameras
    assert cams_line(places, None, "Avli on The Park is nice") == ""                        # no plan, no link target
    assert cams_line(places, "p1", "Try Athena or Avli on The Park").count("seatall://") == 2
    assert cams_line(places, "p1", "See [x](seatall://cams/p1/o1) Avli on The Park") == ""   # never twice
    assert cams_line(places, "p1", "Nothing named here") == ""
