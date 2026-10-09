"""Live fan-out helpers: what to NOTIFY, who should hear it, what a reconnect missed.

NOTIFY carries ids only (never message text); the receiving server loads the
message and its audience from the database.
"""

import json
import uuid

from sqlalchemy import or_, select, text

from app.db.models import Conversation, GroupMember, Message, PlanParticipant
from app.db.session import session_scope

CHANNEL = "conversation_events"
REPLAY_LIMIT = 500


def notify_message(session, conversation_id: uuid.UUID, message_id: int) -> None:
    """Queue a NOTIFY in the caller's transaction; it is delivered when that commits."""
    session.execute(text("SELECT pg_notify(:ch, :payload)"),
                    {"ch": CHANNEL, "payload": json.dumps({"c": str(conversation_id), "m": message_id})})


def audience(session, conv: Conversation) -> set[str]:
    """User ids who may see this conversation's messages."""
    if conv.kind == "assistant":
        return {str(conv.owner_user_id)}
    if conv.kind == "group":
        rows = select(GroupMember.user_id).where(GroupMember.group_id == conv.group_id, GroupMember.status == "active")
    else:
        rows = select(PlanParticipant.user_id).where(PlanParticipant.plan_id == conv.plan_id, PlanParticipant.user_id.is_not(None))
    return {str(u) for u in session.scalars(rows)}


def load_event(message_id: int) -> tuple[set[str], dict] | None:
    """(audience user ids, message) for a NOTIFY about `message_id`; None if it is gone."""
    from app.chat.service import _names, message_dict

    with session_scope() as s:
        msg = s.get(Message, message_id)
        if msg is None or msg.deleted_at is not None:
            return None
        conv = s.get(Conversation, msg.conversation_id)
        return audience(s, conv), message_dict(msg, _names(s, [msg]))


def messages_after(user_id: str, last_id: int, limit: int = REPLAY_LIMIT) -> list[dict]:
    """Messages newer than `last_id` in every conversation this user belongs to, oldest first."""
    from app.chat.service import _names, message_dict

    uid = uuid.UUID(user_id)
    with session_scope() as s:
        mine = select(Conversation.id).where(or_(
            Conversation.owner_user_id == uid,
            Conversation.group_id.in_(select(GroupMember.group_id).where(
                GroupMember.user_id == uid, GroupMember.status == "active")),
            Conversation.plan_id.in_(select(PlanParticipant.plan_id).where(PlanParticipant.user_id == uid)),
        ))
        rows = list(s.scalars(select(Message).where(
            Message.conversation_id.in_(mine), Message.id > last_id, Message.deleted_at.is_(None),
        ).order_by(Message.id).limit(limit)))
        names = _names(s, rows)
        return [message_dict(m, names) for m in rows]
