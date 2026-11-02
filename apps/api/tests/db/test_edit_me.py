"""Changing your own name and @username (UX v2 / B-V1): format, uniqueness, reserved names (no LLM).

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient

from app.data import directory
from scripts.seed import sid

SAM, MAYA = (str(sid("user", h)) for h in ("sam", "maya"))


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def put(client, user=SAM, **body):
    return client.put("/api/me", params={"user_id": user}, json=body)


def test_a_new_name_and_username_show_everywhere_at_once(client):
    r = put(client, full_name="  Samantha   Rivera ", handle="@Sam_R")
    assert r.status_code == 200
    me = r.json()
    assert me["full_name"] == "Samantha Rivera" and me["display_name"] == "Samantha" and me["handle"] == "sam_r"
    assert client.get("/api/me", params={"user_id": SAM}).json()["full_name"] == "Samantha Rivera"
    assert directory.USERS[SAM]["name"] == "Samantha" and directory.USERS[SAM]["handle"] == "sam_r"   # the agent sees it


def test_one_field_at_a_time(client):
    before = client.get("/api/me", params={"user_id": SAM}).json()
    after = put(client, handle="sam_rivera").json()
    assert after["handle"] == "sam_rivera" and after["full_name"] == before["full_name"]


def test_a_taken_username_is_refused_whatever_the_case(client):
    r = put(client, handle="MAYA")
    assert r.status_code == 409 and "taken" in r.json()["detail"]
    assert put(client, handle=client.get("/api/me", params={"user_id": SAM}).json()["handle"]).status_code == 200  # your own is fine


@pytest.mark.parametrize("body", [
    {}, {"full_name": "   "}, {"full_name": "x" * 101}, {"full_name": "y" * 51 + " Z"},
    {"handle": "ab"}, {"handle": "a" * 31}, {"handle": "sam rivera"}, {"handle": "sam-r"}, {"handle": "sam.r"},
    {"handle": "SeatAll"}, {"handle": "@everyone"},
])
def test_bad_or_reserved_values_are_refused(client, body):
    assert put(client, **body).status_code == 422


def test_an_unknown_person_cant_change_anything(client):
    assert put(client, user="00000000-0000-0000-0000-000000000000", full_name="Nobody").status_code == 403
