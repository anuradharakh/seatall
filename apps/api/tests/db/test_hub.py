"""The Messages hub lists every chat a person can open, and only theirs (read-only; no LLM).

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence.messages import save_message
from app.persistence.plans import record_participants
from scripts.seed import sid

ALBERTO, BESTE, MAYA = (str(sid("user", h)) for h in ("alberto", "beste", "maya"))
GROUP_CHAT = str(sid("group-chat", "dinner_duo"))        # Alberto + Beste
VENUES = [{"place_id": "hub-a", "name": "Hub Bistro", "address": "1 A St", "rating": 4.5}]


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def hub(client, user):
    return client.get("/api/me/conversations", params={"user_id": user}).json()["conversations"]


def _private_plan(chat, user=BESTE):
    """A 1:1 chat as /chat/stream stores it: the person's message has no plan, SeatAll's reply does."""
    save_message(chat, user, "Find somewhere for drinks tonight")
    rank_venues.func(venues=VENUES, config={"configurable": {"user_id": user, "thread_id": chat}})
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))
    save_message(chat, user, "Here are a few places: Hub Bistro.", sender_type="agent", plan_id=plan_id)
    return plan_id


def test_a_past_private_chat_is_listed_and_can_be_reopened_with_its_own_chat_id(client):
    plan_id = _private_plan("chat_hub_1")
    mine = [c for c in hub(client, BESTE) if c["kind"] == "private" and c["plan_id"] == plan_id]
    assert len(mine) == 1 and mine[0]["title"] == "SeatAll · Hub Bistro" and mine[0]["thread_id"] == "chat_hub_1"
    assert mine[0]["last_sender"] == "SeatAll" and mine[0]["last_text"].startswith("Here are a few places")

    chat = client.get(f"/api/me/private-chats/{plan_id}", params={"user_id": BESTE}).json()
    assert chat["thread_id"] == "chat_hub_1"                                    # continue in the same chat (same plan + memory)
    assert [(m["sender_type"], m["text"]) for m in chat["messages"]] == [
        ("user", "Find somewhere for drinks tonight"), ("agent", "Here are a few places: Hub Bistro.")]


def test_two_private_chats_stay_apart(client):
    first, second = _private_plan("chat_hub_2a"), _private_plan("chat_hub_2b")
    a = client.get(f"/api/me/private-chats/{first}", params={"user_id": BESTE}).json()["messages"]
    b = client.get(f"/api/me/private-chats/{second}", params={"user_id": BESTE}).json()["messages"]
    assert len(a) == len(b) == 2 and {m["id"] for m in a}.isdisjoint({m["id"] for m in b})


def test_nobody_else_sees_a_private_chat_or_a_chat_they_are_not_in(client):
    plan_id = _private_plan("chat_hub_3")
    assert client.get(f"/api/me/private-chats/{plan_id}", params={"user_id": ALBERTO}).status_code == 404
    assert not any(c["plan_id"] == plan_id for c in hub(client, ALBERTO))

    save_message(GROUP_CHAT, ALBERTO, "dinner friday?")
    assert any(c["kind"] == "group" and c["conversation_id"] == GROUP_CHAT and c["last_text"] == "dinner friday?"
               for c in hub(client, BESTE))                                     # a member sees the group chat
    assert not any(c["conversation_id"] == GROUP_CHAT for c in hub(client, MAYA))  # a non-member doesn't


def test_a_plans_shared_chat_is_listed_for_its_people(client):
    record_participants("chat_hub_4", ALBERTO, None, [ALBERTO, BESTE])
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == "chat_hub_4")))
    shared = [c for c in hub(client, BESTE) if c["kind"] == "plan" and c["plan_id"] == plan_id]
    assert len(shared) == 1 and "invited Beste" in (shared[0]["last_text"] or "")
    assert not any(c["plan_id"] == plan_id and c["kind"] == "plan" for c in hub(client, MAYA))
