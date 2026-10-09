"""S8a gate: who may post and read in a conversation, dedupe, history paging, plan threads.

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import resolve_participants
from app.db.models import Conversation, GroupMember, Message
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))
GROUP_CHAT = str(sid("group-chat", "dinner_duo"))
ASSISTANT = str(sid("assistant", "alberto"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def outsider(seeded):
    """An active user who is not in Dinner Duo."""
    with session_scope() as s:
        group_id = s.scalar(select(Conversation.group_id).where(Conversation.id == uuid.UUID(GROUP_CHAT)))
        members = set(s.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group_id)))
        others = [sid("user", h) for h in ("beste", "minhae", "diego", "jordan", "priya")]
    return str(next(u for u in others if u not in members))


def post(client, conv, user, text="hi", **body):
    return client.post(f"/api/conversations/{conv}/messages", params={"user_id": user}, json={"text": text, **body})


def test_member_posts_and_outsider_is_refused(client, outsider):
    r = post(client, GROUP_CHAT, ALBERTO, "dinner friday?")
    assert r.status_code == 200 and r.json()["created"] is True
    m = r.json()["message"]
    assert (m["sender_name"], m["sender_type"], m["text"]) == ("Alberto", "user", "dinner friday?")

    assert post(client, GROUP_CHAT, outsider).status_code == 403
    assert client.get(f"/api/conversations/{GROUP_CHAT}/messages", params={"user_id": outsider}).status_code == 403
    assert post(client, str(uuid.uuid4()), ALBERTO).status_code == 404
    assert post(client, GROUP_CHAT, "not-a-user").status_code == 403


def test_assistant_conversation_belongs_to_its_owner(client, outsider):
    assert post(client, ASSISTANT, ALBERTO).status_code == 200
    assert post(client, ASSISTANT, outsider).status_code == 403


def test_text_rules_and_mentions(client):
    assert post(client, GROUP_CHAT, ALBERTO, "   ").status_code == 422
    assert post(client, GROUP_CHAT, ALBERTO, "x" * 2001).status_code == 422
    assert post(client, GROUP_CHAT, ALBERTO, "hi", client_msg_id="nope").status_code == 422
    assert post(client, GROUP_CHAT, ALBERTO, "@SeatAll pick a place").json()["message"]["mentions_agent"] is True


def test_client_msg_id_makes_retries_safe(client):
    cmid = str(uuid.uuid4())
    first = post(client, GROUP_CHAT, ALBERTO, "once", client_msg_id=cmid).json()
    again = post(client, GROUP_CHAT, ALBERTO, "once", client_msg_id=cmid).json()
    assert first["created"] is True and again["created"] is False
    assert first["message"]["id"] == again["message"]["id"]
    with session_scope() as s:
        assert s.query(Message).filter_by(client_msg_id=uuid.UUID(cmid)).count() == 1


def test_history_pages_backwards_in_order(client):
    ids = [post(client, GROUP_CHAT, ALBERTO, f"page {i}").json()["message"]["id"] for i in range(5)]
    first = client.get(f"/api/conversations/{GROUP_CHAT}/messages", params={"user_id": ALBERTO, "limit": 2}).json()
    assert [m["id"] for m in first["messages"]] == ids[-2:] and first["has_more"] is True
    older = client.get(f"/api/conversations/{GROUP_CHAT}/messages",
                       params={"user_id": ALBERTO, "limit": 2, "before": first["messages"][0]["id"]}).json()
    assert [m["id"] for m in older["messages"]] == ids[-4:-2]


def test_plan_thread_exists_once_two_people_are_in_the_plan(client, outsider):
    resolve_participants.func(config={"configurable": {"user_id": ALBERTO, "thread_id": GROUP_CHAT}}, people_text="")
    with session_scope() as s:
        conv = s.scalar(select(Conversation).where(Conversation.kind == "plan"))
    assert conv is not None
    assert post(client, str(conv.id), ALBERTO, "plan chat").status_code == 200
    assert post(client, str(conv.id), outsider).status_code == 403
