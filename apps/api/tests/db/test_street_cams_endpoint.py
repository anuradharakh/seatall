"""The street-cams endpoints: members only, only once a table is booked, images only via the API."""

from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app.services import street_cams
from tests.db.test_book_endpoint import ALBERTO, BESTE, make_plan
from tests.db.test_booking_sync import OTHER

CAM = {"label": "Wacker Dr.", "distance_m": 420, "age_min": 4, "snapshot": "https://cctv.travelmidwest.com/s/wacker.jpg"}
LOOP = {**OTHER, "place_id": "pl-cams", "name": "Cams Cafe", "lat": 41.8896, "lng": -87.6330}


@pytest.fixture(scope="module", autouse=True)
def database_and_provider(seeded, provider):
    """The migrated, seeded database and the running booking service."""


@pytest.fixture(scope="module")
def client():
    return TestClient(__import__("main").app)


@pytest.fixture(scope="module")
def booked(client):
    plan, option = make_plan("cams-1", venue=LOOP)
    body = {"option_id": option, "phone": "312-555-0101", "confirm": True}
    assert client.post(f"/api/plans/{plan}/book", params={"user_id": ALBERTO}, json=body).json()["booked"] is True
    return plan


def test_nothing_before_a_booking_and_for_strangers(client, monkeypatch):
    monkeypatch.setattr(street_cams, "cameras_near", lambda lat, lng: [CAM] if lat else [])
    plan, _ = make_plan("cams-0", venue=LOOP)
    assert client.get(f"/api/plans/{plan}/street-cams", params={"user_id": BESTE}).json() == {"cameras": []}
    stranger = "00000000-0000-0000-0000-000000000001"
    assert client.get(f"/api/plans/{plan}/street-cams", params={"user_id": stranger}).status_code == 403
    assert client.get("/api/plans/00000000-0000-0000-0000-000000000000/street-cams", params={"user_id": BESTE}).status_code == 404


def test_booked_plan_lists_cameras_near_the_venue(client, booked, monkeypatch):
    seen = []
    monkeypatch.setattr(street_cams, "cameras_near", lambda lat, lng: seen.append((lat, lng)) or [CAM])
    cams = client.get(f"/api/plans/{booked}/street-cams", params={"user_id": BESTE}).json()["cameras"]
    assert seen == [(41.8896, -87.6330)]
    assert cams[0]["label"] == "Wacker Dr." and cams[0]["distance_m"] == 420
    assert unquote(cams[0]["image_path"]).endswith(CAM["snapshot"]) and "cctv" not in cams[0]["label"]


def test_image_goes_through_the_api_and_refuses_other_urls(client, booked, monkeypatch):
    monkeypatch.setattr(street_cams, "fetch_image", lambda url: b"\xff\xd8jpeg" if url == CAM["snapshot"] else None)
    r = client.get(f"/api/plans/{booked}/street-cams/image", params={"user_id": BESTE, "u": CAM["snapshot"]})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content.startswith(b"\xff\xd8")
    assert client.get(f"/api/plans/{booked}/street-cams/image", params={"user_id": BESTE, "u": "https://evil.example.com/a.jpg"}).status_code == 404
    assert client.get(f"/api/plans/{booked}/street-cams/image", params={"user_id": "00000000-0000-0000-0000-000000000001", "u": CAM["snapshot"]}).status_code == 403


def test_gallery_has_photos_and_cameras_for_any_option(client, booked, monkeypatch):
    from app.services import place_photos
    monkeypatch.setattr(street_cams, "cameras_near", lambda lat, lng: [CAM])
    monkeypatch.setattr(place_photos, "photo_refs", lambda pid: [{"name": "places/x/photos/y", "credit": "Sam P"}])
    monkeypatch.setattr(place_photos, "photo_bytes", lambda name: b"\xff\xd8jpeg" if name == "places/x/photos/y" else None)
    view = client.get(f"/api/plans/{booked}", params={"user_id": BESTE}).json()
    option = view["options"][0]["id"]
    g = client.get(f"/api/plans/{booked}/options/{option}/gallery", params={"user_id": BESTE}).json()
    assert g["name"] == "Cams Cafe" and g["photos"][0]["credit"] == "Sam P" and g["cameras"][0]["label"] == "Wacker Dr."
    photo = client.get(f"/api/plans/{booked}/options/{option}/photo", params={"user_id": BESTE, "i": 0})
    assert photo.status_code == 200 and photo.content.startswith(b"\xff\xd8")
    assert client.get(f"/api/plans/{booked}/options/{option}/photo", params={"user_id": BESTE, "i": 5}).status_code == 404
    stranger = "00000000-0000-0000-0000-000000000001"
    assert client.get(f"/api/plans/{booked}/options/{option}/gallery", params={"user_id": stranger}).status_code == 403
    other = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/plans/{booked}/options/{other}/gallery", params={"user_id": BESTE}).status_code == 404
