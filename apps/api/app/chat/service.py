"""Conversations and messages: access rules, posting and history (DATA_MODEL.md §2.5).

Access (ROLLOUT_PLAN S8): `group` -> active members, `plan` -> participants,
`assistant` -> its owner. Anyone else is refused.
"""

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.chat.events import notify_message
from app.db.models import Conversation, GroupMember, Message, PlanParticipant, User
from app.db.session import session_scope
from app.persistence.messages import MAX_TEXT, _uuid

DEFAULT_PAGE = 50
MAX_PAGE = 100


class ChatError(Exception):
    """`kind` is one of: not_found, forbidden, invalid."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def can_access(session, conv: Conversation, user_id: uuid.UUID) -> bool:
    if conv.kind == "assistant":
        return conv.owner_user_id == user_id
    if conv.kind == "group":
        return session.scalar(select(GroupMember.user_id).where(
            GroupMember.group_id == conv.group_id, GroupMember.user_id == user_id,
            GroupMember.status == "active")) is not None
    return session.scalar(select(PlanParticipant.id).where(
        PlanParticipant.plan_id == conv.plan_id, PlanParticipant.user_id == user_id)) is not None


def _conversation_for(session, conversation_id: str, user_id: str) -> tuple[Conversation, uuid.UUID]:
    cid, uid = _uuid(conversation_id), _uuid(user_id)
    conv = session.get(Conversation, cid) if cid else None
    if conv is None:
        raise ChatError("not_found", "Conversation not found")
    if uid is None or session.get(User, uid) is None or not can_access(session, conv, uid):
        raise ChatError("forbidden", "You are not part of this conversation")
    return conv, uid


def message_dict(msg: Message, names: dict) -> dict:
    return {
        "id": msg.id,
        "conversation_id": str(msg.conversation_id),
        "plan_id": str(msg.plan_id) if msg.plan_id else None,
        "sender_type": msg.sender_type,
        "sender_user_id": str(msg.sender_user_id) if msg.sender_user_id else None,
        "sender_name": names.get(msg.sender_user_id) or ("SeatAll" if msg.sender_type == "agent" else None),
        "text": msg.text,
        "card": msg.card,
        "card_type": msg.card_type,
        "mentions_agent": msg.mentions_agent,
        "client_msg_id": str(msg.client_msg_id) if msg.client_msg_id else None,
        "created_at": msg.created_at.isoformat(),
        # SeatAll spoke up on its own (an event-driven nudge, app/agents/triggers.py): which event, else None (B-V4)
        "trigger_kind": names.get(("trigger", msg.id)),
    }


def _names(session, msgs: list[Message]) -> dict:
    """Sender names by user id, plus ("trigger", message id) -> trigger kind for SeatAll's nudges among `msgs`."""
    ids = {m.sender_user_id for m in msgs if m.sender_user_id}
    out: dict = {u.id: u.display_name for u in session.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    agent_ids = [m.id for m in msgs if m.sender_type == "agent"]
    if agent_ids:
        from app.db.models import AgentTrigger
        out.update({("trigger", mid): kind for mid, kind in session.execute(
            select(AgentTrigger.message_id, AgentTrigger.kind).where(AgentTrigger.message_id.in_(agent_ids)))})
    return out


def post_message(user_id: str, conversation_id: str, text: str, client_msg_id: str | None = None) -> tuple[dict, bool, str]:
    """Save a member's message. Returns (message, created, conversation kind); created is
    False when `client_msg_id` was already posted to this conversation (a retry)."""
    text = (text or "").strip()
    if not text:
        raise ChatError("invalid", "Message text is empty")
    if len(text) > MAX_TEXT:
        raise ChatError("invalid", f"Message is longer than {MAX_TEXT} characters")
    cmid = None
    if client_msg_id is not None:
        cmid = _uuid(client_msg_id)
        if cmid is None:
            raise ChatError("invalid", "client_msg_id must be a UUID")

    with session_scope() as s:
        conv, uid = _conversation_for(s, conversation_id, user_id)
        if cmid:
            dup = s.scalar(select(Message).where(Message.conversation_id == conv.id, Message.client_msg_id == cmid))
            if dup:
                return message_dict(dup, _names(s, [dup])), False, conv.kind
        msg = Message(conversation_id=conv.id, sender_type="user", sender_user_id=uid, text=text,
                      mentions_agent="@seatall" in text.lower(), client_msg_id=cmid)
        s.add(msg)
        try:
            s.flush()
        except IntegrityError:          # a concurrent retry won the race
            s.rollback()
            dup = s.scalar(select(Message).where(Message.conversation_id == conv.id, Message.client_msg_id == cmid))
            return message_dict(dup, _names(s, [dup])), False, conv.kind
        s.execute(update(Conversation).where(Conversation.id == conv.id)
                  .values(last_message_id=msg.id, updated_at=func.now()))
        notify_message(s, conv.id, msg.id)
        return message_dict(msg, _names(s, [msg])), True, conv.kind


def list_messages(user_id: str, conversation_id: str, before: int | None = None, limit: int = DEFAULT_PAGE) -> dict:
    """History, oldest first. `before` is a message id: returns the page just older than it."""
    limit = max(1, min(limit, MAX_PAGE))
    with session_scope() as s:
        conv, _ = _conversation_for(s, conversation_id, user_id)
        q = select(Message).where(Message.conversation_id == conv.id, Message.deleted_at.is_(None))
        if before is not None:
            q = q.where(Message.id < before)
        rows = list(s.scalars(q.order_by(Message.id.desc()).limit(limit + 1)))
        has_more = len(rows) > limit
        rows = list(reversed(rows[:limit]))
        names = _names(s, rows)
        return {"messages": [message_dict(m, names) for m in rows], "has_more": has_more}


def ensure_plan_conversation(session, plan_id: uuid.UUID) -> None:
    """A plan gets its own group thread once it has 2 or more participants."""
    if session.scalar(select(Conversation.id).where(Conversation.plan_id == plan_id)) is not None:
        return
    count = session.scalar(select(func.count()).select_from(PlanParticipant).where(PlanParticipant.plan_id == plan_id))
    if count >= 2:
        session.add(Conversation(kind="plan", plan_id=plan_id))
