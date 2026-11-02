"""UX v2 / B-V6 gate: after a group is made, any member adds a friend, the admin hands the role on, and anyone
leaves, with the rules decided 2026-11-02: the admin can't leave while others remain (make someone else admin
first), nor can the organizer of one of the group's open plans (hand it off first). Leaving answers "can't make it"
on the group's open plans; each change is a system line in the group chat; the last one out archives the group.

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Group, GroupMember, Message, Plan, PlanParticipant
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid

ALBERTO, BESTE, MINHAE, DIEGO = (str(sid("user", h)) for h in ("alberto", "beste", "minhae", "diego"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def post(client, path, user, **body):
    return client.post(path, params={"user_id": user}, json=body or None)


def new_group(client, name, members=(BESTE,)):
    """Alberto (admin) and `members`; Alberto adds Diego as a friend first so he can be added later."""
    post(client, "/api/me/friends", ALBERTO, handle="diego")
    r = post(client, "/api/groups", ALBERTO, name=name, member_ids=list(members))
    assert r.status_code == 200, r.text
    return r.json()


def lines(conversation_id):
    with session_scope() as s:
        return [m.text for m in s.scalars(select(Message).where(
            Message.conversation_id == uuid.UUID(conversation_id), Message.sender_type == "system").order_by(Message.id))]


def handles(group):
    return {m["handle"]: m["role"] for m in group["members"]}


def test_any_member_adds_a_friend_and_the_chat_says_so(client):
    g = new_group(client, "Add Test")
    post(client, "/api/me/friends", BESTE, handle="minhae")
    r = post(client, f"/api/groups/{g['id']}/members", BESTE, user_id=MINHAE)       # Beste is a plain member
    assert r.status_code == 200 and handles(r.json())["minhae"] == "member"
    assert lines(g["conversation_id"])[-1] == "Beste added Minhae."
    again = post(client, f"/api/groups/{g['id']}/members", ALBERTO, user_id=MINHAE)
    assert again.status_code == 409                                                  # already in


def test_adding_is_only_for_members_and_only_friends(client):
    g = new_group(client, "Add Rules")
    friends = {f["id"] for f in client.get("/api/me/friends", params={"user_id": BESTE}).json()["friends"]}
    stranger = next(str(sid("user", h)) for h in ("priya", "jordan", "tom", "maya", "sam", "samchen", "aisha")
                    if str(sid("user", h)) not in friends)
    assert post(client, f"/api/groups/{g['id']}/members", BESTE, user_id=stranger).status_code == 422
    assert post(client, f"/api/groups/{g['id']}/members", BESTE, user_id=BESTE).status_code == 422
    assert post(client, f"/api/groups/{g['id']}/members", MINHAE, user_id=DIEGO).status_code == 404   # not a member
    assert post(client, f"/api/groups/{uuid.uuid4()}/members", BESTE, user_id=ALBERTO).status_code == 404


def test_the_admin_must_hand_the_role_on_before_leaving(client):
    g = new_group(client, "Admin Leaves")
    refused = post(client, f"/api/groups/{g['id']}/leave", ALBERTO)
    assert refused.status_code == 409 and "admin" in refused.json()["detail"]
    assert post(client, f"/api/groups/{g['id']}/admin", BESTE, user_id=BESTE).status_code == 403      # not the admin
    assert post(client, f"/api/groups/{g['id']}/admin", ALBERTO, user_id=ALBERTO).status_code == 422  # yourself
    r = post(client, f"/api/groups/{g['id']}/admin", ALBERTO, user_id=BESTE)
    assert r.status_code == 200 and handles(r.json()) == {"alberto": "member", "beste": "admin"}
    assert r.json()["is_admin"] is False
    assert lines(g["conversation_id"])[-1] == "Beste is now the group admin."

    assert post(client, f"/api/groups/{g['id']}/leave", ALBERTO).status_code == 200
    assert lines(g["conversation_id"])[-1] == "Alberto left the group."
    mine = client.get("/api/me/groups", params={"user_id": ALBERTO}).json()["groups"]
    assert all(x["id"] != g["id"] for x in mine)                                     # gone from his list
    theirs = next(x for x in client.get("/api/me/groups", params={"user_id": BESTE}).json()["groups"] if x["id"] == g["id"])
    assert set(handles(theirs)) == {"beste"}


def test_leaving_declines_the_groups_open_plans_but_an_organizer_must_hand_off_first(client):
    g = new_group(client, "Plan Leaves", members=(BESTE, MINHAE))
    record_participants(g["conversation_id"], ALBERTO, g["id"], [ALBERTO, BESTE, MINHAE])
    with session_scope() as s:
        part = s.scalar(select(PlanParticipant).join(Plan, Plan.id == PlanParticipant.plan_id).where(
            Plan.group_id == uuid.UUID(g["id"]), PlanParticipant.user_id == uuid.UUID(BESTE)))
        plan_id = str(part.plan_id)
        part.response_status = "accepted"

    r = post(client, f"/api/groups/{g['id']}/leave", BESTE)
    assert r.status_code == 200 and r.json()["declined_plans"] == [plan_id]
    with session_scope() as s:
        status = s.scalar(select(PlanParticipant.response_status).where(
            PlanParticipant.plan_id == uuid.UUID(plan_id), PlanParticipant.user_id == uuid.UUID(BESTE)))
        assert status == "declined"
        assert s.get(GroupMember, (uuid.UUID(g["id"]), uuid.UUID(BESTE))).status == "left"

    # Alberto organizes that plan: even as a member (not admin) he can't leave until it's handed off
    post(client, f"/api/groups/{g['id']}/admin", ALBERTO, user_id=MINHAE)
    refused = post(client, f"/api/groups/{g['id']}/leave", ALBERTO)
    assert refused.status_code == 409 and "hand it off" in refused.json()["detail"]


def test_someone_who_left_can_be_added_back_and_the_last_one_out_archives_it(client):
    g = new_group(client, "Back Again")
    post(client, f"/api/groups/{g['id']}/admin", ALBERTO, user_id=BESTE)
    assert post(client, f"/api/groups/{g['id']}/leave", ALBERTO).status_code == 200
    post(client, "/api/me/friends", BESTE, handle="alberto")
    back = post(client, f"/api/groups/{g['id']}/members", BESTE, user_id=ALBERTO)
    assert back.status_code == 200 and handles(back.json()) == {"alberto": "member", "beste": "admin"}

    assert post(client, f"/api/groups/{g['id']}/leave", ALBERTO).status_code == 200
    assert post(client, f"/api/groups/{g['id']}/leave", BESTE).status_code == 200    # alone now: may leave
    with session_scope() as s:
        assert s.get(Group, uuid.UUID(g["id"])).status == "archived"
    assert post(client, f"/api/groups/{g['id']}/members", BESTE, user_id=ALBERTO).status_code == 404
