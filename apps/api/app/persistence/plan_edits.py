"""Organizer edits to a plan: reschedule, hand off, cancel (QA TEST_001 T05/T06, DATA_MODEL plans).

Every edit
  - is organizer-only,
  - locks the plan row so two edits can't interleave,
  - refuses a stale `expected_version` (the chat and the web wizard edit the same plan; a client
    that last saw version N must not silently overwrite version N+1),
  - bumps `plans.version`, tells the people involved (alert + a line in the chat).
`revision` counts changes to what people agreed to (the time); a new revision resets RSVPs.
"""

import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.db.models import Booking, Plan, PlanParticipant, User
from app.db.session import session_scope
from app.persistence import plan_chat
from app.persistence.messages import _uuid
from app.persistence.plan_chat import PlanActionError
from app.persistence.plans import CURRENT, OPEN


def locked_plan(session, plan_id: str, user_id: str, expected_version: int | None = None, statuses=CURRENT) -> Plan:
    """The plan, row-locked, after checking the caller is its organizer and the version is current."""
    pid, uid = _uuid(plan_id), _uuid(user_id)
    plan = session.scalar(select(Plan).where(Plan.id == pid).with_for_update()) if pid else None
    if plan is None:
        raise PlanActionError("not_found", "Plan not found")
    if uid is None or plan.organizer_id != uid:
        raise PlanActionError("forbidden", "Only the plan's organizer can do that")
    if plan.status not in statuses:
        raise PlanActionError("conflict", f"This plan is {plan.status}")
    if expected_version is not None and expected_version != plan.version:
        raise PlanActionError("conflict", f"The plan changed (it is now version {plan.version}); reload and try again")
    return plan


def when_text(moment: datetime, tz: str) -> str:
    return f"{moment.astimezone(ZoneInfo(tz)):%a %b %-d at %-I:%M %p}"


def parse_when(value, tz: str) -> datetime:
    """An ISO 8601 string (or datetime) as an aware datetime; a missing zone means the plan's own."""
    try:
        moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise PlanActionError("invalid", "Give the time as an ISO 8601 date and time, e.g. 2026-10-18T13:00")
    return moment if moment.tzinfo else moment.replace(tzinfo=ZoneInfo(tz))


def reschedule_in(session, plan: Plan, actor: uuid.UUID, start_at: datetime, end_at: datetime | None) -> str:
    """Apply a new time to a locked plan; returns the announcement. Used by reschedule and by accepted suggestions."""
    if start_at <= datetime.now(timezone.utc):
        raise PlanActionError("invalid", "That time is already past")
    if end_at is not None and end_at <= start_at:
        raise PlanActionError("invalid", "The end must be after the start")
    if plan.status not in OPEN:
        raise PlanActionError("conflict", "A booked plan can't be moved: cancel the booking first")
    plan.start_at, plan.end_at = start_at, end_at
    plan.revision += 1
    plan.version += 1
    # Everyone agreed to the old time; the organizer chose the new one, the rest are asked again.
    for part in session.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.is_organizer.is_(False))):
        if part.response_status != "declined":
            part.response_status, part.responded_at = "pending", None
    name = session.get(User, actor).display_name
    line = f"{name} moved the plan to {when_text(start_at, plan.timezone)}. Please confirm again."
    plan_chat.notify(session, plan, "plan_updated", line, actor=actor)
    return line


def reschedule(plan_id: str, user_id: str, start_at, end_at=None, expected_version: int | None = None) -> dict:
    uid = _uuid(user_id)
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, expected_version, statuses=OPEN + ("booked",))
        start = parse_when(start_at, plan.timezone)
        end = parse_when(end_at, plan.timezone) if end_at else None
        line = reschedule_in(s, plan, uid, start, end)
        conv, out = plan_chat.conversation_id(s, plan), {"version": plan.version, "revision": plan.revision, "start_at": start.isoformat()}
    plan_chat.announce(conv, user_id, line, plan_id)
    return out


def hand_off(plan_id: str, user_id: str, new_organizer_id: str, expected_version: int | None = None) -> dict:
    """Give the plan to an accepted participant. They become the one organizer (and the only one who can book)."""
    uid, new = _uuid(user_id), _uuid(new_organizer_id)
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, expected_version)
        target = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == new)) if new else None
        if target is None or new == uid:
            raise PlanActionError("invalid", "Pick another person who is in this plan")
        if target.response_status != "accepted":
            raise PlanActionError("invalid", "A plan can only be handed to someone who has accepted it")
        old = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid))
        old.is_organizer = False
        s.flush()                                        # at most one organizer per plan (partial unique index)
        target.is_organizer, plan.organizer_id = True, new
        plan.version += 1
        line = f"{s.get(User, uid).display_name} handed the plan to {s.get(User, new).display_name}, who is now the organizer."
        plan_chat.notify(s, plan, "plan_updated", line, actor=uid)
        conv, out = plan_chat.conversation_id(s, plan), {"organizer_id": str(new), "version": plan.version}
    plan_chat.announce(conv, user_id, line, plan_id)
    return out


def cancel_plan(plan_id: str, user_id: str, with_booking: bool = False, expected_version: int | None = None) -> dict:
    """Cancel the whole plan and tell everyone. A plan with a live booking also needs that booking cancelled."""
    from app.services import booking_flow

    uid = _uuid(user_id)
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, expected_version, statuses=OPEN + ("booked",))
        live = s.scalar(select(func.count()).select_from(Booking).where(
            Booking.plan_id == plan.id, Booking.status.in_(("held", "confirmed"))))
        if live and not with_booking:
            raise PlanActionError("conflict", "This plan has a booking. Cancelling the plan also cancels it: confirm with with_booking=true")
        thread_id = plan.thread_id
    if live:
        result = booking_flow.cancel_booking(plan_id, user_id, True)        # cancels at the provider, tells everyone
        if not result.get("cancelled"):
            raise PlanActionError("conflict", result.get("message", "The booking could not be cancelled"))
        return {"status": "cancelled", "booking_cancelled": True, "fee_cents": result.get("fee_cents", 0)}
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, None, statuses=OPEN + ("booked",))
        plan.status, plan.cancelled_at, plan.version = "cancelled", func.now(), plan.version + 1
        line = f"{s.get(User, uid).display_name} cancelled the plan."
        plan_chat.notify(s, plan, "plan_cancelled", line, actor=uid)
        conv = plan_chat.conversation_id(s, plan)
    plan_chat.announce(conv, user_id, line, plan_id)
    return {"status": "cancelled", "booking_cancelled": False}
