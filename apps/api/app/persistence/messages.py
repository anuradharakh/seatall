"""Saving chat messages to Postgres (DATA_MODEL.md §2.5).

Every user message and every agent reply is stored in its conversation. Saving is
best-effort: a database hiccup is logged and never breaks the chat turn.
"""

import logging
import uuid

from sqlalchemy import func, select, update

from app.chat.events import notify_message
from app.db.models import Conversation, Message
from app.db.session import session_scope

log = logging.getLogger(__name__)

MAX_TEXT = 2000  # messages.text_length check constraint


def _uuid(value) -> uuid.UUID | None:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def resolve_conversation(session, chat_id: str, user_id: str) -> uuid.UUID | None:
    """The conversation a chat belongs to.

    A chat ID that is an existing conversation (a group chat) is used as is. Any
    other ID (a client-generated private-chat ID) falls back to the user's own
    assistant conversation. None when the user does not exist.
    """
    conv_id = _uuid(chat_id)
    if conv_id and session.scalar(select(Conversation.id).where(Conversation.id == conv_id)):
        return conv_id
    owner = _uuid(user_id)
    if not owner:
        return None
    return session.scalar(
        select(Conversation.id).where(Conversation.kind == "assistant", Conversation.owner_user_id == owner)
    )


def save_message(
    chat_id: str,
    user_id: str,
    text: str,
    sender_type: str = "user",
    plan_id: str | None = None,
    card: dict | None = None,
    card_type: str | None = None,
) -> int | None:
    """Store one message; returns its id, or None if it could not be saved.

    sender_type "user" is attributed to `user_id`; "agent" and "system" have no sender row.
    """
    try:
        with session_scope() as s:
            conv_id = resolve_conversation(s, chat_id, user_id)
            if conv_id is None:
                return None
            msg = Message(
                conversation_id=conv_id,
                plan_id=_uuid(plan_id),
                sender_type=sender_type,
                sender_user_id=_uuid(user_id) if sender_type == "user" else None,
                text=(text or "")[:MAX_TEXT] or None,
                card=card,
                card_type=card_type,
                mentions_agent=sender_type == "user" and "@seatall" in (text or "").lower(),
            )
            s.add(msg)
            s.flush()
            s.execute(
                update(Conversation)
                .where(Conversation.id == conv_id)
                .values(last_message_id=msg.id, updated_at=func.now())
            )
            notify_message(s, conv_id, msg.id)
            return msg.id
    except Exception:
        log.exception("could not save %s message (chat=%s, user=%s)", sender_type, chat_id, user_id)
        return None
