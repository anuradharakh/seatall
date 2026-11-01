"""Unread counts (UX refresh B1): what the Messages icon and the chat list count, and marking a chat read (no LLM).

Run with local Postgres up:  make test-db
"""

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.persistence.messages import save_message
from scripts.seed import sid
from tests.db.conftest import API_DIR
from tests.db.test_hub import _private_plan

ALBERTO, BESTE, MAYA = (str(sid("user", h)) for h in ("alberto", "beste", "maya"))
GROUP_CHAT = str(sid("group-chat", "dinner_duo"))        # Alberto + Beste


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def unread(client, user, conversation_id=GROUP_CHAT):
    items = client.get("/api/me/conversations", params={"user_id": user}).json()["conversations"]
    return next(c["unread"] for c in items if c["conversation_id"] == conversation_id)


def read(client, user, conversation_id=GROUP_CHAT, up_to=None):
    return client.post(f"/api/conversations/{conversation_id}/read", params={"user_id": user},
                       json={"up_to": up_to} if up_to is not None else None)


def test_others_messages_count_until_read_and_your_own_never_do(client):
    read(client, BESTE); read(client, ALBERTO)
    save_message(GROUP_CHAT, ALBERTO, "dinner friday?")
    save_message(GROUP_CHAT, ALBERTO, "or saturday")
    assert unread(client, BESTE) == 2 and unread(client, ALBERTO) == 0

    r = read(client, BESTE)
    assert r.status_code == 200 and r.json()["unread"] == 0 and unread(client, BESTE) == 0
    save_message(GROUP_CHAT, ALBERTO, "?")
    assert unread(client, BESTE) == 1


def test_read_up_to_only_moves_forward_and_never_past_the_newest(client):
    read(client, BESTE)
    first = save_message(GROUP_CHAT, ALBERTO, "one")
    save_message(GROUP_CHAT, ALBERTO, "two")
    assert read(client, BESTE, up_to=first).json()["unread"] == 1          # seen "one", not "two" yet
    assert read(client, BESTE, up_to=first - 5).json()["unread"] == 1      # an older marker doesn't undo it
    marked = read(client, BESTE, up_to=10**12).json()                     # beyond the newest: clamped
    assert marked["unread"] == 0
    save_message(GROUP_CHAT, ALBERTO, "three")
    assert unread(client, BESTE) == 1                                       # a message after the clamp still counts
    assert marked["last_read_message_id"] < 10**12


def test_only_people_in_the_chat_can_mark_it_read(client):
    assert read(client, MAYA).status_code == 403
    assert read(client, BESTE, conversation_id="00000000-0000-0000-0000-000000000000").status_code == 404


def test_a_seatall_reply_after_you_left_counts_in_the_private_chat(client):
    plan_id = _private_plan("chat_unread_1")
    assistant = client.get("/api/me", params={"user_id": BESTE}).json()["assistant_conversation_id"]

    def private():
        items = client.get("/api/me/conversations", params={"user_id": BESTE}).json()["conversations"]
        return next(c["unread"] for c in items if c["kind"] == "private" and c["plan_id"] == plan_id)

    assert private() == 1                                                   # SeatAll's reply; your own message doesn't count
    read(client, BESTE, conversation_id=assistant)
    assert private() == 0


def test_existing_chats_start_read_after_the_migration(client):
    read(client, BESTE)
    save_message(GROUP_CHAT, ALBERTO, "before the migration")
    assert unread(client, BESTE) == 1
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    command.downgrade(cfg, "0007_weather_trigger")                         # no markers at all
    command.upgrade(cfg, "head")                                            # every member starts at the newest message
    assert unread(client, BESTE) == 0 and unread(client, ALBERTO) == 0
