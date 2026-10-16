"""RSVP: going, can't make it, or undecided again (QA TEST_001 T04).

A decline is not a deletion: the person stays on the plan marked declined. Their vote is
removed, they no longer count as eligible to vote, and their preferences stop shaping the
plan's venue ranking. The organizer cannot decline without handing the plan to someone first.
"""

import uuid
from collections import Counter

from sqlalchemy import delete, func, select

from app.db.models import Plan, PlanParticipant, PlanVote, User
from app.db.session import session_scope
from app.persistence import plan_chat
from app.persistence.messages import _uuid
from app.persistence.plan_chat import PlanActionError
from app.persistence.plans import CURRENT

STATUSES = ("pending", "accepted", "declined")
LINES = {"accepted": "{name} is going.", "declined": "{name} can't make it.", "pending": "{name} is undecided again."}


def set_rsvp(plan_id: str, user_id: str, status: str) -> dict:
    """Record this participant's answer; returns their status and the plan's tally."""
    if status not in STATUSES:
        raise PlanActionError("invalid", f"status must be one of: {', '.join(STATUSES)}")
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None:
            raise PlanActionError("forbidden", "You are not part of this plan")
        if plan.status not in CURRENT:
            raise PlanActionError("conflict", f"This plan is {plan.status}; it can't be answered any more")
        if status == "declined" and me.is_organizer:
            raise PlanActionError("conflict", "The organizer can't decline: hand the plan to someone else first")
        changed = me.response_status != status
        if changed:
            me.response_status = status
            me.responded_at = func.now() if status != "pending" else None
            if status == "declined":
                s.execute(delete(PlanVote).where(PlanVote.plan_id == plan.id, PlanVote.participant_id == me.id))
            name = s.get(User, uid).display_name
            line = LINES[status].format(name=name)
            plan_chat.notify(s, plan, "rsvp_changed", line, only=[plan.organizer_id], actor=uid)
            conv = plan_chat.conversation_id(s, plan)
        tally = Counter(s.scalars(select(PlanParticipant.response_status).where(PlanParticipant.plan_id == plan.id)))
    if changed:
        plan_chat.announce(conv, user_id, line, plan_id)
    return {"status": status, "counts": {k: tally.get(k, 0) for k in STATUSES}}


def declined_user_ids(session, thread_id: str, plan_id: str | None = None) -> set[str]:
    """Members who declined the run's plan (so planning leaves them out)."""
    from app.persistence.plans import current_plan
    plan = current_plan(session, thread_id, plan_id)
    if plan is None:
        return set()
    return {str(u) for u in session.scalars(select(PlanParticipant.user_id).where(
        PlanParticipant.plan_id == plan.id, PlanParticipant.response_status == "declined", PlanParticipant.user_id.is_not(None)))}
