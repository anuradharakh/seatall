"""The landing screen's list: demo people first (Anu second), a brand-new person is a guest."""

from fastapi.testclient import TestClient

import main
from app.data import directory

EMPTY = {k: None for k in ("dietary", "cuisines_like", "cuisines_dislike", "vibe", "budget_tier", "home_area", "preferred_times")}


def full(handle, last=None, declined=(), **prefs):
    return {"user_id": handle, "handle": handle, "name": handle.title(), "last_name": last,
            "preferences": {**EMPTY, **prefs}, "meta": {"declined": list(declined)}}


def flat(handle):
    return {"user_id": handle, "name": handle.title(), "member_type": "seatall_member", "preferences": {}}


def listed(monkeypatch, people):
    monkeypatch.setattr(main, "MOCK_USERS", {p["user_id"]: flat(p["user_id"]) for p in people})
    monkeypatch.setattr("app.data.directory.USERS", {p["user_id"]: p for p in people})
    return TestClient(main.app).get("/users", params={"user_id": "anyone"}).json()      # the list needs a sign-in; the URL fallback stands in here


def test_demo_people_come_first_with_anu_second_and_the_rest_keep_their_order(monkeypatch):
    people = [full(h, cuisines_like=["Thai"]) for h in ["sam", "minhae", "diego", "anu", "beste", "alberto", "priya"]]
    assert [u["handle"] for u in listed(monkeypatch, people)] == ["alberto", "anu", "beste", "minhae", "sam", "diego", "priya"]


def test_someone_who_has_told_us_nothing_is_a_guest_but_declining_or_a_partial_profile_makes_you_a_member(monkeypatch):
    people = [full("sam", last="Rivera"), full("tom", declined=["dietary"], dietary=None), full("priya", dietary=["halal"]),
              full("beste", cuisines_like=[])]          # answered "none": that is an answer
    users = {u["handle"]: u for u in listed(monkeypatch, people)}
    assert {h: u["account_label"] for h, u in users.items()} == {
        "sam": "Guest", "tom": "SeatAll member", "priya": "SeatAll member", "beste": "SeatAll member"}
    assert users["sam"]["last_name"] == "Rivera"
    assert all(u["member_type"] == "seatall_member" for u in users.values())      # planning behaviour is unchanged
