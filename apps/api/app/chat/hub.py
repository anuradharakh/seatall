"""The Messages hub: every conversation a person can open, newest first (read-only).

Three kinds show up, each with its latest message:
  group    a Friends-tab group chat the person is an active member of
  plan     a plan's shared chat the person is in
  private  a past 1:1 chat with SeatAll, one per plan worked on in private

A person's 1:1 chats all live in their one `assistant` conversation (messages.resolve_conversation). SeatAll's
replies there carry the plan they were about; the person's own messages don't. So a private chat is rebuilt by
giving each of the person's messages the plan of the SeatAll reply that came right after it. Reopening it uses
the plan's original chat id (`plans.thread_id`), so the agent carries on with the same plan and memory.

Each item carries `unread`: messages from others since the person last read that chat (app/chat/reads.py). The
private chats share one marker, the one on the `assistant` conversation.

Nothing here writes or reaches the agent.
"""

import uuid

from sqlalchemy import select

from app.chat.reads import read_up_to, unread_counts
from app.chat.service import _names, message_dict
from app.db.models import Conversation, Group, GroupMember, Message, Plan, PlanOption, PlanParticipant
from app.db.session import session_scope
from app.persistence.messages import _uuid

PREVIEW = 120


class HubError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def _plan_name(session, plan: Plan, viewer=None) -> str:
    """The same name the Plans tab shows (persistence.plans.plan_name): never the place being voted on."""
    from app.db.models import Group, User
    from app.persistence.plans import plan_name
    group = session.get(Group, plan.group_id) if plan.group_id else None
    others = [] if group else list(session.scalars(select(User.display_name).join(PlanParticipant, PlanParticipant.user_id == User.id)
                                                   .where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id != viewer,
                                                          PlanParticipant.response_status != "declined")))
    return plan_name(plan, group, others)


def _preview(msg: Message | None, names: dict) -> dict:
    if msg is None:
        return {"last_text": None, "last_sender": None, "last_at": None}
    who = "SeatAll" if msg.sender_type == "agent" else names.get(msg.sender_user_id) if msg.sender_type == "user" else None
    text = (msg.text or ("Shared some places" if msg.card_type == "options" else "")).strip()
    return {"last_text": text[:PREVIEW], "last_sender": who, "last_at": msg.created_at.isoformat()}


def _assistant_id(session, owner: uuid.UUID) -> uuid.UUID | None:
    return session.scalar(select(Conversation.id).where(Conversation.kind == "assistant", Conversation.owner_user_id == owner))


def _private_threads(session, owner: uuid.UUID) -> dict[uuid.UUID, list[Message]]:
    """The person's 1:1 messages split by plan: each of their messages joins the plan of the next SeatAll reply."""
    conv = _assistant_id(session, owner)
    if conv is None:
        return {}
    threads: dict[uuid.UUID, list[Message]] = {}
    waiting: list[Message] = []
    for m in session.scalars(select(Message).where(Message.conversation_id == conv, Message.deleted_at.is_(None))
                             .order_by(Message.id)):
        if m.plan_id is None:
            waiting.append(m)                 # the person's message: its plan is the next reply's
            continue
        threads.setdefault(m.plan_id, []).extend(waiting + [m])
        waiting = []
    return threads


def my_conversations(user_id: str) -> list[dict]:
    """Every chat this person can open, most recent activity first. A cancelled (deleted) plan's chats are left out:
    its plan chat and the private SeatAll chat about it (decided 2026-11-02: deleting old drafts clears Messages too)."""
    uid = _uuid(user_id)
    if uid is None:
        raise HubError("invalid", "Unknown user")
    out = []
    with session_scope() as s:
        groups = s.execute(select(Conversation, Group).join(Group, Group.id == Conversation.group_id)
                           .join(GroupMember, GroupMember.group_id == Group.id)
                           .where(Conversation.kind == "group", GroupMember.user_id == uid,
                                  GroupMember.status == "active")).all()
        plans = s.execute(select(Conversation, Plan).join(Plan, Plan.id == Conversation.plan_id)
                          .join(PlanParticipant, PlanParticipant.plan_id == Plan.id)
                          .where(Conversation.kind == "plan", PlanParticipant.user_id == uid, Plan.status != "cancelled")).all()
        last = {}
        for conv, _ in groups + plans:
            last[conv.id] = s.scalar(select(Message).where(Message.conversation_id == conv.id, Message.deleted_at.is_(None))
                                     .order_by(Message.id.desc()).limit(1))
        private = _private_threads(s, uid)
        private_plans = {p.id: p for p in s.scalars(select(Plan).where(Plan.id.in_(list(private))))} if private else {}
        names = _names(s, [m for m in last.values() if m] + [msgs[-1] for msgs in private.values()])
        unread = unread_counts(s, uid, list(last))
        assistant = _assistant_id(s, uid) if private else None
        private_read = read_up_to(s, uid, assistant) if assistant else 0

        for conv, group in groups:
            out.append({"kind": "group", "conversation_id": str(conv.id), "group_id": str(group.id), "plan_id": None,
                        "title": group.name, "unread": unread[conv.id], **_preview(last[conv.id], names)})
        for conv, plan in plans:
            out.append({"kind": "plan", "conversation_id": str(conv.id), "group_id": None, "plan_id": str(plan.id),
                        "title": _plan_name(s, plan, uid), "plan_status": plan.status, "unread": unread[conv.id],
                        **_preview(last[conv.id], names)})
        for plan_id, msgs in private.items():
            plan = private_plans.get(plan_id)
            if plan is None or plan.status == "cancelled":
                continue
            out.append({"kind": "private", "conversation_id": None, "group_id": None, "plan_id": str(plan_id),
                        "thread_id": plan.thread_id, "title": f"SeatAll · {_plan_name(s, plan, uid)}",
                        "plan_status": plan.status,
                        "unread": sum(1 for m in msgs if m.id > private_read and m.sender_type != "user"),
                        **_preview(msgs[-1], names)})
    out.sort(key=lambda c: c["last_at"] or "", reverse=True)
    return out


def private_chat(user_id: str, plan_id: str) -> dict:
    """One past 1:1 chat (oldest first) and the chat id to continue it with."""
    uid, pid = _uuid(user_id), _uuid(plan_id)
    if uid is None or pid is None:
        raise HubError("invalid", "Unknown chat")
    with session_scope() as s:
        msgs = _private_threads(s, uid).get(pid)
        plan = s.get(Plan, pid)
        if not msgs or plan is None:
            raise HubError("not_found", "That chat was not found")
        names = _names(s, msgs)
        return {"plan_id": str(pid), "thread_id": plan.thread_id, "title": f"SeatAll · {_plan_name(s, plan, uid)}",
                "messages": [message_dict(m, names) for m in msgs]}
