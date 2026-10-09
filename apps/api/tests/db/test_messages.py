"""S7a gate: every user and agent message lands in its conversation (no LLM needed).

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from sqlalchemy import select

from app.db.models import Conversation, Message
from app.db.session import session_scope
from app.persistence.messages import save_message
from scripts.seed import sid


@pytest.fixture
def db(seeded):
    return seeded


def _messages(conv_id):
    with session_scope() as s:
        return list(s.scalars(select(Message).where(Message.conversation_id == conv_id).order_by(Message.id)))


def test_private_chat_goes_to_the_users_assistant_conversation(db):
    user = str(sid("user", "alberto"))
    conv = sid("assistant", "alberto")
    uid = save_message("client-chat-123", user, "find me ramen")
    aid = save_message("client-chat-123", user, "Here are three options", sender_type="agent")

    msgs = [m for m in _messages(conv) if m.id in (uid, aid)]
    assert [(m.sender_type, m.text) for m in msgs] == [("user", "find me ramen"), ("agent", "Here are three options")]
    assert msgs[0].sender_user_id == uuid.UUID(user) and msgs[1].sender_user_id is None
    with session_scope() as s:
        assert s.get(Conversation, conv).last_message_id == aid


def test_group_chat_uses_the_group_conversation_and_flags_mentions(db):
    from app.data.directory import GROUPS
    g = next(g for g in GROUPS.values() if g.get("chat_id"))
    user = str(sid("user", "alberto"))
    mid = save_message(g["chat_id"], user, "@SeatAll dinner Friday?")

    msg = next(m for m in _messages(uuid.UUID(g["chat_id"])) if m.id == mid)
    assert msg.mentions_agent is True


def test_long_text_is_truncated_and_bad_user_never_raises(db):
    user = str(sid("user", "alberto"))
    mid = save_message("c", user, "x" * 5000, sender_type="agent")
    assert len(next(m for m in _messages(sid("assistant", "alberto")) if m.id == mid).text) == 2000
    assert save_message("c", "user_001", "hi") is None      # unknown user: skipped, no crash
