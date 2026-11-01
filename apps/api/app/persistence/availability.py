"""Free times people offer for a plan, and the group-level answer built from them (S15c).

Slots are per participant and per plan. Only the person who entered them can see or change them;
everyone else gets the combined result (see services/plan_availability.py).
"""

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from app.data import directory
from app.db.models import AvailabilitySlot, Guest, Plan, PlanParticipant, User
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.persistence.plan_chat import PlanActionError
from app.persistence.plans import CURRENT, current_plan
from app.persistence import calendar
from app.services import plan_availability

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
    """Busy intervals from the person's calendar, or None when they have no working connection."""
    return calendar.busy(user_id, time_min, time_max)


def for_plan(thread_id: str, member_ids: list[str], tz_name: str, now: datetime | None = None, busy_for=None,
             plan_id: str | None = None, day=None) -> dict:
    """The group-level answer for this chat's plan (or just `member_ids` when there is no plan yet). `day`: only that
    day (a date asked about); otherwise the next 7 days plus the plan's own day."""
    busy_for = busy_for or calendar_busy
    now = now or datetime.now(timezone.utc)
    with session_scope() as s:
        plan = current_plan(s, thread_id, plan_id) if thread_id else None
        at = plan.start_at if plan is not None else None
        bounds = plan_availability.bounds_for(now, ZoneInfo(tz_name), day=day, at=at)
        time_min = now.isoformat()
        time_max = (bounds[-1][1] if bounds else now + timedelta(days=plan_availability.DAYS_AHEAD)).isoformat()
        people = _people(s, plan, member_ids, busy_for, time_min, time_max)
    return plan_availability.compute(people, tz_name, now, at=at, day=day)


def _people(s, plan, member_ids: list[str], busy_for, time_min: str, time_max: str) -> list[dict]:
    """What is known about each person for this plan (or just `member_ids` when there is no plan yet): their
    calendar's busy times, the free times they entered, and their usual times. Declined people are left out."""
    people = []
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
    return people


def event_fits(thread_id: str, member_ids: list[str], tz_name: str, events: list[dict], now: datetime | None = None,
               busy_for=None, plan_id: str | None = None) -> list[dict]:
    """How well the group's time fits each event (counts only; see plan_availability.fit). `events` carry `start_at` and
    `end_at` (datetimes). The people are the chat's plan's (declined ones left out), else `member_ids`."""
    if not events:
        return []
    busy_for = busy_for or calendar_busy
    now = now or datetime.now(timezone.utc)
    horizon = max((e["end_at"] or e["start_at"]) for e in events)
    time_min = now.isoformat()
    time_max = min(horizon, now + timedelta(days=plan_availability.MAX_DAYS_AHEAD)).isoformat()
    with session_scope() as s:
        plan = current_plan(s, thread_id, plan_id) if thread_id else None
        people = _people(s, plan, member_ids, busy_for, time_min, time_max)
    return [plan_availability.fit(people, tz_name, e["start_at"], e["end_at"], now, bool(e.get("all_day"))) for e in events]


def free_times(plan_id: str, user_id: str, days: int = 14, now: datetime | None = None, busy_for=None) -> dict:
    """How many of the plan's people are free at each usual start time over the next `days` (the time picker's
    "4/5 free"). Counts only, never who; only someone in the plan can ask."""
    busy_for = busy_for or calendar_busy
    now = now or datetime.now(timezone.utc)
    days = max(1, min(int(days), MAX_DAYS_AHEAD))
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None:
            raise PlanActionError("forbidden", "You are not part of this plan")
        people = _people(s, plan, [], busy_for, now.isoformat(), (now + timedelta(days=days)).isoformat())
        tz_name = plan.timezone
    return plan_availability.counts(people, tz_name, now, days=days)
