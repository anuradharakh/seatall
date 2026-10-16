"""Shared plumbing for plan actions (RSVP, suggestions, reschedule, ...): errors, who gets told, where it is said.

Every plan action tells the people involved twice: a bell alert (notifications) and, for things
the whole group should see, a system line in the chat the plan lives in.
"""

import uuid

from sqlalchemy import select

from app.chat.service import ensure_plan_conversation
from app.db.models import Conversation, Notification, Plan, PlanParticipant
from app.persistence.messages import _uuid, save_message

# kind -> HTTP status, shared by every plan-action router
HTTP_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422, "conflict": 409}


class PlanActionError(Exception):
    """`kind` is one of: not_found, forbidden, invalid, conflict."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def conversation_id(session, plan: Plan) -> uuid.UUID | None:
    """Where plan news is posted: the group chat the plan was made in (where its people are
    reading), otherwise the plan's own thread (made once it has two or more people)."""
    origin = _uuid(plan.thread_id)
    chat = session.get(Conversation, origin) if origin else None
    if chat is not None and chat.kind == "group":
        return chat.id
    ensure_plan_conversation(session, plan.id)
    session.flush()
    return session.scalar(select(Conversation.id).where(Conversation.plan_id == plan.id))


def notify(session, plan: Plan, kind: str, body: str, actor: uuid.UUID | None = None,
           only: list[uuid.UUID] | None = None) -> None:
    """A bell alert for the people in the plan (members only, not the actor; guests have no account)."""
    q = select(PlanParticipant.user_id).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None))
    for uid in session.scalars(q):
        if uid == actor or (only is not None and uid not in only):
            continue
        session.add(Notification(user_id=uid, plan_id=plan.id, group_id=plan.group_id, type=kind, body=body))


def announce(conversation: uuid.UUID | None, actor_id: str, text: str, plan_id: str) -> None:
    """Say it in the chat as a system line (call after the transaction commits)."""
    if conversation:
        save_message(str(conversation), actor_id, text, sender_type="system", plan_id=plan_id)
