"""S8d gate: friends (one-sided, no accept flow) and groups created by an admin from friends.

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient

from app.data import directory
from scripts.seed import sid

ALBERTO, BESTE, MINHAE, DIEGO = (str(sid("user", h)) for h in ("alberto", "beste", "minhae", "diego"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def get(client, path, user=ALBERTO, **params):
    return client.get(path, params={"user_id": user, **params})


def test_me_includes_the_assistant_conversation(client):
    body = get(client, "/api/me").json()
    assert body["handle"] == "alberto" and body["assistant_conversation_id"] == str(sid("assistant", "alberto"))
    assert get(client, "/api/me", user="nobody").status_code == 403


def test_search_by_handle_or_exact_email_without_leaking_emails(client):
    by_handle = get(client, "/api/users/search", q="@diego").json()["users"]
    assert [u["handle"] for u in by_handle] == ["diego"] and "email" not in by_handle[0]
    assert [u["handle"] for u in get(client, "/api/users/search", q="diego@example.com").json()["users"]] == ["diego"]
    assert get(client, "/api/users/search", q="@alberto").json()["users"] == []        # never yourself
    assert get(client, "/api/users/search", q="dieg").json()["users"] == []            # exact only
    assert get(client, "/api/users/search", q="  ").status_code == 422


def test_adding_a_friend_is_one_sided_and_idempotent(client):
    names = lambda user: {f["handle"]: f["via"] for f in get(client, "/api/me/friends", user=user).json()["friends"]}
    assert "diego" not in names(ALBERTO)
    for _ in range(2):
        assert client.post("/api/me/friends", params={"user_id": ALBERTO}, json={"handle": "@diego"}).status_code == 200
    assert names(ALBERTO)["diego"] == "friend"
    assert "alberto" not in names(DIEGO)                       # no request/accept: Diego did not add back
    assert client.post("/api/me/friends", params={"user_id": ALBERTO}, json={"handle": "alberto"}).status_code == 422
    assert client.post("/api/me/friends", params={"user_id": ALBERTO}, json={"handle": "ghost"}).status_code == 404


def test_friends_list_includes_people_from_shared_groups(client):
    mates = {f["handle"] for f in get(client, "/api/me/friends", user=ALBERTO).json()["friends"] if f["via"] == "group"}
    groups = get(client, "/api/me/groups").json()["groups"]
    in_groups = {m["handle"] for g in groups for m in g["members"]} - {"alberto"}
    assert mates <= in_groups


def test_admin_creates_a_group_from_friends_with_its_conversation(client):
    r = client.post("/api/groups", params={"user_id": ALBERTO}, json={"name": "Sushi Squad", "member_ids": [BESTE, MINHAE]})
    assert r.status_code == 200
    g = r.json()
    assert g["name"] == "Sushi Squad" and g["is_admin"] is True and g["conversation_id"]
    assert {(m["handle"], m["role"]) for m in g["members"]} == {("alberto", "admin"), ("beste", "member"), ("minhae", "member")}

    seen = [x for x in get(client, "/api/me/groups", user=BESTE).json()["groups"] if x["name"] == "Sushi Squad"]
    assert len(seen) == 1 and seen[0]["is_admin"] is False
    posted = client.post(f"/api/conversations/{g['conversation_id']}/messages", params={"user_id": BESTE}, json={"text": "hi squad"})
    assert posted.status_code == 200
    assert any(x["name"] == "Sushi Squad" for x in directory.GROUPS.values())      # the agent can resolve it


def test_group_rules(client):
    friends = {f["id"] for f in get(client, "/api/me/friends").json()["friends"]}
    stranger = next(str(sid("user", h)) for h in ("priya", "jordan", "tom", "maya", "anu", "sam", "samchen", "aisha")
                    if str(sid("user", h)) not in friends)
    mk = lambda **b: client.post("/api/groups", params={"user_id": ALBERTO}, json=b).status_code
    assert mk(name="Nope", member_ids=[stranger]) == 422          # only friends
    assert mk(name="  ", member_ids=[BESTE]) == 422
    assert mk(name="Alone", member_ids=[]) == 422
    assert mk(name="Bad", member_ids=["not-a-uuid"]) == 422
