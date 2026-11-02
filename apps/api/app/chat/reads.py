"""Unread counts (UX refresh B1): how far each person has read each chat, WhatsApp style.

A row in `conversation_reads` says "read up to message N"; no row means nothing read yet. Unread = the messages after
N that someone else sent (yours never count), not deleted. The marker only moves forward, and only to a message the
chat really has, so a late or repeated "read" can't hide newer messages. The 1:1 SeatAll chats all live in the
person's one `assistant` conversation, so one marker covers them all (decided 2026-10-29).
"""

import uuid

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.chat.service import _conversation_for
from app.db.models import ConversationRead, Message
from app.db.session import session_scope


def _not_mine(uid: uuid.UUID):
    return or_(Message.sender_type != "user", Message.sender_user_id != uid)


def unread_counts(session, user_id: uuid.UUID, conversation_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Unread messages per conversation, for one person (0 for a chat with none)."""
    if not conversation_ids:
        return {}
    read = ConversationRead
    rows = session.execute(
        select(Message.conversation_id, func.count())
        .outerjoin(read, and_(read.conversation_id == Message.conversation_id, read.user_id == user_id))
        .where(Message.conversation_id.in_(conversation_ids), Message.deleted_at.is_(None), _not_mine(user_id),
               Message.id > func.coalesce(read.last_read_message_id, 0))
        .group_by(Message.conversation_id)).all()
    counts = dict(rows)
    return {cid: counts.get(cid, 0) for cid in conversation_ids}


def read_up_to(session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> int:
    """The id of the newest message this person has read in a conversation (0: none)."""
    return session.scalar(select(ConversationRead.last_read_message_id).where(
        ConversationRead.conversation_id == conversation_id, ConversationRead.user_id == user_id)) or 0


def mark_read(user_id: str, conversation_id: str, up_to: int | None = None) -> dict:
    """Mark a conversation read up to `up_to` (default: its newest message). Only people in the chat can."""
    with session_scope() as s:
        conv, uid = _conversation_for(s, conversation_id, user_id)
        newest = s.scalar(select(func.max(Message.id)).where(Message.conversation_id == conv.id)) or 0
        target = min(up_to, newest) if up_to is not None else newest
        if target > 0:
            stmt = insert(ConversationRead).values(conversation_id=conv.id, user_id=uid, last_read_message_id=target)
            s.execute(stmt.on_conflict_do_update(
                index_elements=[ConversationRead.conversation_id, ConversationRead.user_id],
                set_={"last_read_message_id": func.greatest(ConversationRead.last_read_message_id, target),
                      "updated_at": func.now()}))
        _opened_its_plans(s, uid, conv)
        return {"conversation_id": str(conv.id), "last_read_message_id": read_up_to(s, uid, conv.id),
                "unread": unread_counts(s, uid, [conv.id])[conv.id]}


def _opened_its_plans(session, uid: uuid.UUID, conv) -> None:
    """Reading a plan's chat opens that plan; reading a group chat opens the group's current plans (Plans tab: they
    stop being invitations). The private SeatAll chat opens nothing here."""
    from app.db.models import Plan
    from app.persistence.plans import CURRENT, mark_seen
    if conv.kind == "plan":
        mark_seen(session, uid, [conv.plan_id])
    elif conv.kind == "group":
        mark_seen(session, uid, list(session.scalars(select(Plan.id).where(Plan.group_id == conv.group_id, Plan.status.in_(CURRENT)))))
