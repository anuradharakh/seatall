"""Free times people offer for a plan, and the group-level answer built from them (S15c).

Slots are per participant and per plan. Only the person who entered them can see or change them;
everyone else gets the combined result (see services/plan_availability.py).
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.data import directory
from app.db.models import AvailabilitySlot, Guest, Plan, PlanParticipant, User
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.persistence.plan_chat import PlanActionError
from app.persistence.plans import CURRENT, current_plan
from app.services import google_calendar, plan_availability
from app.persistence import tokens

MAX_SLOTS = 20
MAX_DAYS_AHEAD = 30


def _parse(value, tz: str) -> datetime:
    from app.persistence.plan_edits import parse_when
    return parse_when(value, tz)


def set_slots(plan_id: str, user_id: str, slots: list[dict]) -> dict:
    """Replace this participant's free times for the plan."""
    pid, uid = _uuid(plan_id), _uuid(user_id)
    if len(slots or []) > MAX_SLOTS:
        raise PlanActionError("invalid", f"At most {MAX_SLOTS} free times")
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None or me.response_status == "declined":
            raise PlanActionError("forbidden", "Only people who are in the plan can offer free times")
        if plan.status not in CURRENT:
            raise PlanActionError("conflict", f"This plan is {plan.status}")
        now, parsed = datetime.now(timezone.utc), []
        for slot in slots or []:
            start, end = _parse(slot.get("start_at"), plan.timezone), _parse(slot.get("end_at"), plan.timezone)
            if end <= start:
                raise PlanActionError("invalid", "Each free time must end after it starts")
            if end <= now or start > now + timedelta(days=MAX_DAYS_AHEAD):
                raise PlanActionError("invalid", f"Free times must be in the next {MAX_DAYS_AHEAD} days")
            parsed.append((start, end))
        s.execute(delete(AvailabilitySlot).where(AvailabilitySlot.plan_id == plan.id, AvailabilitySlot.participant_id == me.id))
        s.add_all(AvailabilitySlot(plan_id=plan.id, participant_id=me.id, start_at=a, end_at=b) for a, b in parsed)
        return {"slots": len(parsed)}


def my_slots(plan_id: str, user_id: str) -> list[dict]:
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid)) if pid and uid else None
        if me is None:
            raise PlanActionError("forbidden", "You are not part of this plan")
        rows = s.scalars(select(AvailabilitySlot).where(AvailabilitySlot.participant_id == me.id).order_by(AvailabilitySlot.start_at))
        return [{"start_at": r.start_at.isoformat(), "end_at": r.end_at.isoformat()} for r in rows]


def calendar_busy(user_id: str, time_min: str, time_max: str):
    """Busy intervals from the person's calendar, or None when they have none connected (S16 moves this to Postgres)."""
    tok = tokens.get_token(user_id)
    if not tok:
        return None
    try:
        raw = google_calendar.free_busy(tok, time_min, time_max)
        return [(_aware(b["start"]), _aware(b["end"])) for b in raw]
    except Exception:
        return None           # an expired or broken connection counts as no calendar


def _aware(value: str) -> datetime:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def for_plan(thread_id: str, member_ids: list[str], tz_name: str, now: datetime | None = None, busy_for=None) -> dict:
    """The group-level answer for this chat's plan (or just `member_ids` when there is no plan yet)."""
    busy_for = busy_for or calendar_busy
    now = now or datetime.now(timezone.utc)
    time_min, time_max = now.isoformat(), (now + timedelta(days=plan_availability.DAYS_AHEAD)).isoformat()
    people = []
    with session_scope() as s:
        plan = current_plan(s, thread_id) if thread_id else None
        if plan is not None:
            parts = list(s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.response_status != "declined")))
        else:
            parts = []
        by_user = {p.user_id: p for p in parts if p.user_id}
        ids = [u for u in map(_uuid, member_ids or []) if u] or list(by_user)
        for uid in dict.fromkeys(ids):
            if plan is not None and uid not in by_user:
                continue                                                         # declined or not in the plan
            user = s.get(User, uid)
            if user is None:
                continue
            part = by_user.get(uid)
            slots = [(r.start_at, r.end_at) for r in s.scalars(select(AvailabilitySlot).where(AvailabilitySlot.participant_id == part.id))] if part else []
            prefs = (directory.USERS.get(str(uid)) or {}).get("preferences", {}).get("preferred_times")
            people.append({"name": user.display_name, "busy": busy_for(str(uid), time_min, time_max), "slots": slots, "preferred": prefs})
        for part in parts:                                                      # guests have no calendar or profile
            if part.guest_id:
                guest = s.get(Guest, part.guest_id)
                slots = [(r.start_at, r.end_at) for r in s.scalars(select(AvailabilitySlot).where(AvailabilitySlot.participant_id == part.id))]
                people.append({"name": guest.display_name if guest else "A guest", "busy": None, "slots": slots, "preferred": None})
    return plan_availability.compute(people, tz_name, now)
