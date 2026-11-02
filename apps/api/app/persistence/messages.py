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
    reply_to_id: int | None = None,
    trigger_id: str | None = None,
) -> int | None:
    """Store one message; returns its id, or None if it could not be saved.

    sender_type "user" is attributed to `user_id`; "agent" and "system" have no sender row.
    `trigger_id`: the agent_triggers row this nudge answers; it is linked in the same transaction, so the live
    event already shows the message as a nudge (UX v2 / B-V4).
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
                reply_to_id=reply_to_id,
                mentions_agent=sender_type == "user" and "@seatall" in (text or "").lower(),
            )
            s.add(msg)
            s.flush()
            s.execute(
                update(Conversation)
                .where(Conversation.id == conv_id)
                .values(last_message_id=msg.id, updated_at=func.now())
            )
            if trigger_id:
                from app.db.models import AgentTrigger
                s.execute(update(AgentTrigger).where(AgentTrigger.id == _uuid(trigger_id)).values(message_id=msg.id))
            notify_message(s, conv_id, msg.id)
            return msg.id
    except Exception:
        log.exception("could not save %s message (chat=%s, user=%s)", sender_type, chat_id, user_id)
        return None


def shared_conversation_id(chat_id: str) -> uuid.UUID | None:
    """The conversation this chat id IS (a group or plan chat), or None for a private chat.

    A user's private chats all share one assistant conversation, so their history must not be
    read from `messages`; a group chat's history must be, because other members write to it.
    """
    cid = _uuid(chat_id)
    if cid is None:
        return None
    with session_scope() as s:
        return s.scalar(select(Conversation.id).where(Conversation.id == cid, Conversation.kind != "assistant"))


def recent_history(conversation_id: uuid.UUID, limit: int = 20) -> list[dict]:
    """The last messages of a shared conversation as the fallback pipeline expects them (oldest first)."""
    try:
        with session_scope() as s:
            rows = list(s.scalars(
                select(Message).where(Message.conversation_id == conversation_id, Message.text.is_not(None),
                                      Message.sender_type.in_(("user", "agent")), Message.deleted_at.is_(None))
                .order_by(Message.id.desc()).limit(limit)))
        return [{"role": "user" if m.sender_type == "user" else "assistant",
                 "user_id": str(m.sender_user_id) if m.sender_user_id else None, "text": m.text}
                for m in reversed(rows)]
    except Exception:
        log.exception("could not read chat history (conversation=%s)", conversation_id)
        return []


def last_agent_plan(chat_id: str, user_id: str) -> str | None:
    """The plan the last agent run in this chat ended on (recorded on its reply), if any.

    Only the agent's own replies count, so other members' activity (votes, RSVPs) can't move the focus."""
    try:
        with session_scope() as s:
            conv_id = resolve_conversation(s, chat_id, user_id)
            if conv_id is None:
                return None
            plan_id = s.scalar(select(Message.plan_id).where(
                Message.conversation_id == conv_id, Message.sender_type == "agent", Message.plan_id.is_not(None))
                .order_by(Message.id.desc()).limit(1))
            return str(plan_id) if plan_id else None
    except Exception:
        log.exception("could not read the chat's plan focus (chat=%s)", chat_id)
        return None
