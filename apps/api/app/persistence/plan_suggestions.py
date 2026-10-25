"""'Suggest a change': a participant proposes another time, venue or something else (TEST_001 T05).

It is a proposal, never a decline. The organizer decides (no voting): accepting a time
reschedules the plan, accepting a venue makes it the selected option, accepting "other" just
records the answer. Everyone is told what was proposed and what was decided.
"""

import uuid
from datetime import datetime

from sqlalchemy import func, select

from app.db.models import Plan, PlanOption, PlanParticipant, PlanSuggestion, User
from app.db.session import session_scope
from app.persistence import plan_chat, plan_edits
from app.persistence.messages import _uuid
from app.persistence.plan_chat import PlanActionError
from app.persistence.plans import CURRENT, OPEN

KINDS = ("time", "venue", "other")
MAX_NOTE = 500


def _view(s: PlanSuggestion, who: str | None, option: str | None, tz: str) -> dict:
    return {"id": str(s.id), "kind": s.kind, "status": s.status, "by": who, "note": s.note,
            "proposed_start_at": s.proposed_start_at.isoformat() if s.proposed_start_at else None,
            "proposed_option_id": str(s.proposed_option_id) if s.proposed_option_id else None,
            "proposed_option_name": option, "created_at": s.created_at.isoformat()}


def _describe(session, s: PlanSuggestion, plan: Plan) -> str:
    if s.kind == "time":
        text = f"moving it to {plan_edits.when_text(s.proposed_start_at, plan.timezone)}"
    elif s.kind == "venue":
        text = f"going to {session.get(PlanOption, s.proposed_option_id).name} instead"
    else:
        text = "a change"
    return text + (f" ({s.note})" if s.note else "")


def create(plan_id: str, user_id: str, kind: str, proposed_start_at=None, proposed_option_id: str | None = None,
           note: str | None = None) -> dict:
    pid, uid = _uuid(plan_id), _uuid(user_id)
    note = (note or "").strip() or None
    if kind not in KINDS:
        raise PlanActionError("invalid", f"kind must be one of: {', '.join(KINDS)}")
    if note and len(note) > MAX_NOTE:
        raise PlanActionError("invalid", f"The note is longer than {MAX_NOTE} characters")
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None or me.response_status == "declined":
            raise PlanActionError("forbidden", "Only people who are in the plan can suggest a change")
        if plan.status not in CURRENT:
            raise PlanActionError("conflict", f"This plan is {plan.status}")
        start = option = None
        if kind == "time":
            if proposed_start_at is None:
                raise PlanActionError("invalid", "A time suggestion needs a time")
            start = plan_edits.parse_when(proposed_start_at, plan.timezone)
        elif kind == "venue":
            option = s.get(PlanOption, _uuid(proposed_option_id)) if proposed_option_id else None
            if option is None or option.plan_id != plan.id:
                raise PlanActionError("invalid", "That venue is not one of this plan's options")
        elif not note:
            raise PlanActionError("invalid", "Say what you'd like to change")
        row = PlanSuggestion(plan_id=plan.id, participant_id=me.id, kind=kind, proposed_start_at=start,
                             proposed_option_id=option.id if option else None, note=note)
        s.add(row)
        s.flush()
        name = s.get(User, uid).display_name
        line = f"{name} suggests {_describe(s, row, plan)}. {s.get(User, plan.organizer_id).display_name} decides."
        plan_chat.notify(s, plan, "suggestion_made", line, actor=uid, only=[plan.organizer_id])
        conv, out = plan_chat.conversation_id(s, plan), _view(row, name, option.name if option else None, plan.timezone)
    plan_chat.announce(conv, user_id, line, plan_id)
    return out


def list_for(plan_id: str, user_id: str) -> list[dict]:
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        if uid is None or s.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) is None:
            raise PlanActionError("forbidden", "You are not part of this plan")
        rows = s.scalars(select(PlanSuggestion).where(PlanSuggestion.plan_id == plan.id).order_by(PlanSuggestion.created_at))
        out = []
        for row in rows:
            part = s.get(PlanParticipant, row.participant_id)
            option = s.get(PlanOption, row.proposed_option_id) if row.proposed_option_id else None
            out.append(_view(row, s.get(User, part.user_id).display_name if part.user_id else None, option.name if option else None, plan.timezone))
        return out


def resolve(plan_id: str, suggestion_id: str, user_id: str, accept: bool, expected_version: int | None = None,
            start_at=None) -> dict:
    """Accept or dismiss a suggestion. `start_at`: for an accepted time, the time the organizer gave when accepting
    ("Sunday at 6:30" for a suggested "Sunday"): the plan moves once, to that time, and the suggestion is accepted."""
    uid, sid_ = _uuid(user_id), _uuid(suggestion_id)
    with session_scope() as s:
        plan = plan_edits.locked_plan(s, plan_id, user_id, expected_version)
        row = s.get(PlanSuggestion, sid_) if sid_ else None
        if row is None or row.plan_id != plan.id:
            raise PlanActionError("not_found", "Suggestion not found")
        if row.status != "open":
            raise PlanActionError("conflict", f"Already {row.status}")
        part = s.get(PlanParticipant, row.participant_id)
        who = s.get(User, part.user_id).display_name if part.user_id else "Someone"
        what = _describe(s, row, plan)
        if accept and row.kind == "time":
            moving_to = plan_edits.parse_when(start_at, plan.timezone) if start_at else row.proposed_start_at
            line = f"{who}'s suggestion was accepted. " + plan_edits.reschedule_in(s, plan, uid, moving_to, None)   # resets RSVPs
        elif accept and row.kind == "venue":
            plan.selected_option_id, plan.version = row.proposed_option_id, plan.version + 1
            if plan.status == "planning":
                plan.status = "ready_to_book"
            line = f"{s.get(User, uid).display_name} accepted {who}'s suggestion: {what}."
        else:
            plan.version += 1
            line = f"{s.get(User, uid).display_name} {'accepted' if accept else 'declined'} {who}'s suggestion: {what}."
        row.status, row.resolved_at = ("accepted" if accept else "dismissed"), func.now()
        if not (accept and row.kind == "time"):                 # a reschedule has already alerted everyone
            plan_chat.notify(s, plan, "plan_updated", line, actor=uid)
        conv, out = plan_chat.conversation_id(s, plan), {"status": row.status, "version": plan.version, "plan_status": plan.status}
    plan_chat.announce(conv, user_id, line, plan_id)
    return out
