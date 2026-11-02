"""Editing your own preferences on the Profile and in onboarding (UX refresh B4): the three states stay exact.

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient

from app.data import directory
from app.db.models import UserPreferences
from app.db.session import session_scope
from scripts.seed import sid

BESTE, MAYA, SAM, TOM = (str(sid("user", h)) for h in ("beste", "maya", "sam", "tom"))


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def read(client, user):
    return client.get("/api/me/preferences", params={"user_id": user}).json()["fields"]


def put(client, user, changes=None, declined=None, source="profile"):
    return client.put("/api/me/preferences", params={"user_id": user},
                      json={"changes": changes or {}, "declined": declined or [], "source": source})


def test_each_field_says_whether_it_was_answered_left_open_or_declined(client):
    beste = read(client, BESTE)
    assert beste["dietary"] == {**beste["dietary"], "value": [], "state": "answered"}          # answered "none"
    assert beste["cuisines_like"]["value"] == ["Japanese", "Mexican", "Pizza"]
    assert read(client, SAM)["dietary"]["state"] == "unanswered"                               # brand new
    assert read(client, TOM)["budget_tier"]["state"] == "declined"                             # prefers not to say
    choices = client.get("/api/me/preferences", params={"user_id": BESTE}).json()["choices"]
    assert "gluten_free" in choices["dietary"] and "wednesday_evening" in choices["preferred_times"] and len(choices["preferred_times"]) == 21


def test_an_edit_replaces_the_answer_and_records_where_it_came_from(client):
    r = put(client, BESTE, {"cuisines_like": ["thai"], "vibes": ["Cozy"], "budget_tier": 2, "home_area": " West  Loop "})
    assert r.status_code == 200
    f = r.json()["fields"]
    assert f["cuisines_like"]["value"] == ["Thai"]                         # replaced, not added to (chat adds)
    assert f["vibes"]["value"] == ["cozy"] and f["home_area"]["value"] == "West Loop"
    assert f["cuisines_like"]["source"] == "profile" and f["cuisines_like"]["updated_at"]
    assert f["dietary"]["source"] != "profile" and f["dietary"]["value"] == []      # untouched fields stay as they were
    assert directory.USERS[BESTE]["preferences"]["cuisines_like"] == ["Thai"]     # the agent sees it right away


def test_none_and_prefer_not_to_say_are_different_answers(client):
    f = put(client, MAYA, {"dietary": []}, declined=["budget_tier"], source="onboarding").json()["fields"]
    assert f["dietary"]["value"] == [] and f["dietary"]["state"] == "answered" and f["dietary"]["source"] == "onboarding"
    assert f["budget_tier"] == {**f["budget_tier"], "value": None, "state": "declined"}
    assert "budget_tier" in directory.USERS[MAYA]["meta"]["declined"]

    f = put(client, MAYA, {"budget_tier": 3}).json()["fields"]          # answering it later takes it out of declined
    assert f["budget_tier"]["state"] == "answered" and f["budget_tier"]["value"] == 3
    with session_scope() as s:
        assert "budget_tier" not in s.get(UserPreferences, __import__("uuid").UUID(MAYA)).declined_fields


@pytest.mark.parametrize("changes,declined", [
    ({"dietary": ["nut_allergy"]}, []),                 # not one of our dietary values
    ({"budget_tier": 5}, []),
    ({"budget_tier": True}, []),
    ({"preferred_times": ["lunchtime"]}, []),
    ({"favourite_colour": ["red"]}, []),
    ({"dietary": "vegan"}, []),                         # a list, not a string
    ({"home_area": ""}, []),
    ({"vibes": ["cozy"]}, ["vibes"]),                   # answered and declined at once
    ({}, ["favourite_colour"]),
])
def test_bad_answers_are_refused(client, changes, declined):
    assert put(client, SAM, changes, declined).status_code == 422


def test_a_refused_edit_saves_nothing(client):
    before = read(client, BESTE)
    r = put(client, BESTE, {"vibes": ["lively"], "cuisines_like": ["Sushi"], "cuisines_dislike": ["sushi"]})
    assert r.status_code == 422 and "Sushi" in r.json()["detail"]        # can't both like and avoid it
    assert read(client, BESTE)["vibes"] == before["vibes"]


def test_declining_one_side_clears_the_clash(client):
    put(client, BESTE, {"cuisines_dislike": ["Thai"]}, declined=["cuisines_like"])
    f = read(client, BESTE)
    assert f["cuisines_like"]["state"] == "declined" and f["cuisines_dislike"]["value"] == ["Thai"]


def test_only_a_known_person_and_a_known_source(client):
    assert client.get("/api/me/preferences", params={"user_id": "00000000-0000-0000-0000-000000000000"}).status_code == 404
    assert put(client, BESTE, {"vibes": []}, source="chat").status_code == 422


def test_what_you_love_to_do_saves_the_outing_sheets_activity_ids(client):
    choices = client.get("/api/me/preferences", params={"user_id": SAM}).json()["choices"]["activities"]
    keys = {c["key"] for c in choices}
    assert {"restaurant_meal", "karaoke", "house_party"} <= keys and all(c["name"] and c["category"] for c in choices)

    f = put(client, SAM, {"activity_interests": ["karaoke", "restaurant_meal", "karaoke"]}, source="onboarding").json()["fields"]
    assert f["activity_interests"] == {**f["activity_interests"], "value": ["karaoke", "restaurant_meal"], "state": "answered",
                                       "source": "onboarding"}
    assert put(client, SAM, {"activity_interests": []}).json()["fields"]["activity_interests"]["value"] == []   # none
    assert put(client, SAM, {"activity_interests": sorted(keys)}).status_code == 200                           # every tile fits


def test_an_activity_the_sheet_doesnt_have_is_refused(client):
    r = put(client, SAM, {"activity_interests": ["restaurant_meal", "skydiving"]})
    assert r.status_code == 422 and "skydiving" in r.json()["detail"]
