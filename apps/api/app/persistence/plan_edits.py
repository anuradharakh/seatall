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
from app.services import clock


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
    local = moment.astimezone(ZoneInfo(tz))
    return f"{clock.day_text(local)} at {clock.clock_text(local)}"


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
    # Everyone answered for the old time; the organizer chose the new one, the rest are asked again. That includes
    # people who couldn't make the old time: the new one may suit them (decided 2026-10-28, QA R-09).
    for part in session.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.is_organizer.is_(False))):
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


def set_first_time(plan_id: str, user_id: str, start_at) -> dict:
    """Give a plan that has no time yet the one its organizer just stated ("dinner Friday at 8"). Nothing was
    agreed to before, so there is no confirmation, no new revision and no RSVP reset; a plan that already has a
    time is changed only by reschedule (with the organizer's yes)."""
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, statuses=OPEN)
        if plan.start_at is not None:
            raise PlanActionError("conflict", f"The plan already has a time ({when_text(plan.start_at, plan.timezone)}); "
                                              "moving it needs the organizer's yes (set_plan_time asks for it)")
        start = parse_when(start_at, plan.timezone)
        if start <= datetime.now(timezone.utc):
            raise PlanActionError("invalid", "That time is already past")
        plan.start_at = start
        plan.version += 1
        return {"start_at": start.isoformat(), "when": when_text(start, plan.timezone), "version": plan.version}


def occasion_if_empty(plan_id: str, occasion: str) -> bool:
    """Save the occasion routing is sure of ("Birthday") on a plan that has none: the one place it lives, shown
    in the plan block every turn. Never overwrites (the organizer changes it with update_plan_details)."""
    occasion = (occasion or "").strip()[:TEXT_FIELDS["occasion"]]
    pid = _uuid(plan_id)
    if not occasion or pid is None:
        return False
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.id == pid).with_for_update())
        if plan is None or plan.occasion or plan.status not in OPEN:
            return False
        plan.occasion = occasion
        plan.version += 1
        return True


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
    fee_cents = 0
    if live:
        result = booking_flow.cancel_booking(plan_id, user_id, True)        # cancels at the provider, tells everyone
        if not result.get("cancelled"):
            raise PlanActionError("conflict", result.get("message", "The booking could not be cancelled"))
        fee_cents = result.get("fee_cents", 0)
        # cancel_booking keeps the plan (it is back to planning); ending the whole plan is done below
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, None, statuses=OPEN + ("booked",))
        draft = not live and plan.start_at is None          # no time, no table: it's deleted, not called off
        plan.status, plan.cancelled_at, plan.version = "cancelled", func.now(), plan.version + 1
        line = f"{s.get(User, uid).display_name} {'deleted this draft' if draft else 'cancelled the plan'}."
        plan_chat.notify(s, plan, "plan_cancelled", line, actor=uid)
        conv = plan_chat.conversation_id(s, plan)
    plan_chat.announce(conv, user_id, line, plan_id)
    return {"status": "cancelled", "booking_cancelled": bool(live), **({"fee_cents": fee_cents} if live else {})}


# ── details (the "wizard" and the chat edit the same fields) ─────────────────
INTENTS, CATEGORIES = ("dining", "event", "surprise"), ("dining", "event")
TEXT_FIELDS = {"title": 100, "area_preference": 100, "occasion": 100, "time_flexibility": 50, "subcategory": 50}
EDITABLE = set(TEXT_FIELDS) | {"party_size", "budget_tier", "vibes", "intent", "category"}


def _clean_details(changes: dict) -> dict:
    unknown = set(changes) - EDITABLE
    if unknown:
        raise PlanActionError("invalid", f"These can't be edited: {', '.join(sorted(unknown))}")
    out = {}
    for key, value in changes.items():
        if key in TEXT_FIELDS:
            text = (value or "").strip() or None
            if text and len(text) > TEXT_FIELDS[key]:
                raise PlanActionError("invalid", f"{key} is longer than {TEXT_FIELDS[key]} characters")
            out[key] = text
        elif key == "party_size":
            # no upper cap: the booking service checks each venue's own limit (was 20, which refused a party of 25)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise PlanActionError("invalid", "party_size must be a whole number from 1")
            out[key] = value
        elif key == "budget_tier":
            if value is not None and (not isinstance(value, int) or not 1 <= value <= 4):
                raise PlanActionError("invalid", "budget_tier must be 1 to 4")
            out[key] = value
        elif key == "vibes":
            if not isinstance(value, list) or len(value) > 5 or not all(isinstance(v, str) and 0 < len(v.strip()) <= 30 for v in value):
                raise PlanActionError("invalid", "vibes must be up to 5 short words")
            out[key] = [v.strip().lower() for v in value]
        elif key == "intent" and value not in INTENTS or key == "category" and value not in CATEGORIES:
            raise PlanActionError("invalid", f"{key} must be one of: {', '.join(INTENTS if key == 'intent' else CATEGORIES)}")
        else:
            out[key] = value
    if not out:
        raise PlanActionError("invalid", "Nothing to change")
    return out


def update_details(plan_id: str, user_id: str, changes: dict, expected_version: int | None = None) -> dict:
    """Edit the plan's details (title, area, party size, budget, vibes, ...). Organizer only."""
    uid = _uuid(user_id)
    with session_scope() as s:
        plan = locked_plan(s, plan_id, user_id, expected_version, statuses=OPEN)
        clean = _clean_details(changes)
        changed = {k: v for k, v in clean.items() if getattr(plan, k) != v}
        for key, value in changed.items():
            setattr(plan, key, value)
        if changed:
            plan.version += 1
            line = f"{s.get(User, uid).display_name} updated the plan: " + ", ".join(f"{k.replace('_', ' ')} → {v}" for k, v in changed.items()) + "."
            plan_chat.notify(s, plan, "plan_updated", line, actor=uid)
            conv = plan_chat.conversation_id(s, plan)
        out = {"version": plan.version, "changed": sorted(changed)}
    if changed:
        plan_chat.announce(conv, user_id, line, plan_id)
    return out


def set_area(plan_id: str, user_id: str, area: str) -> dict:
    """Anyone in the plan can answer "downtown or nearby?" (TEST_001 T07); it sets the plan's area."""
    from app.db.models import PlanParticipant
    pid, uid = _uuid(plan_id), _uuid(user_id)
    area = (area or "").strip()
    if not area or len(area) > TEXT_FIELDS["area_preference"]:
        raise PlanActionError("invalid", "Say which area, in a few words")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.id == pid).with_for_update()) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None or me.response_status == "declined":
            raise PlanActionError("forbidden", "Only people who are in the plan can set the area")
        if plan.status not in OPEN:
            raise PlanActionError("conflict", f"This plan is {plan.status}")
        if plan.area_preference == area:
            return {"version": plan.version, "changed": []}
        plan.area_preference, plan.version = area, plan.version + 1
        line = f"{s.get(User, uid).display_name} chose the area: {area}."
        plan_chat.notify(s, plan, "plan_updated", line, actor=uid)
        conv, out = plan_chat.conversation_id(s, plan), {"version": plan.version, "changed": ["area_preference"]}
    plan_chat.announce(conv, user_id, line, plan_id)
    return out


BUDGET_WORDS = {1: "$ (cheap)", 2: "$$ (moderate)", 3: "$$$ (pricey)", 4: "$$$$ (splurge)"}


def set_budget(plan_id: str, user_id: str, tier: int) -> dict:
    """Anyone in the plan can say how much to spend ("somewhere cheaper", "$$"); it sets the plan's budget,
    which then wins over everyone's profiles when the group's preferences are combined."""
    from app.db.models import PlanParticipant
    pid, uid = _uuid(plan_id), _uuid(user_id)
    if not isinstance(tier, int) or not 1 <= tier <= 4:
        raise PlanActionError("invalid", "The budget must be 1 ($) to 4 ($$$$)")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.id == pid).with_for_update()) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None or me.response_status == "declined":
            raise PlanActionError("forbidden", "Only people who are in the plan can set the budget")
        if plan.status not in OPEN:
            raise PlanActionError("conflict", f"This plan is {plan.status}")
        if plan.budget_tier == tier:
            return {"version": plan.version, "changed": [], "budget_tier": tier}
        plan.budget_tier, plan.version = tier, plan.version + 1
        line = f"{s.get(User, uid).display_name} set the budget: {BUDGET_WORDS[tier]}."
        plan_chat.notify(s, plan, "plan_updated", line, actor=uid)
        conv, out = plan_chat.conversation_id(s, plan), {"version": plan.version, "changed": ["budget_tier"], "budget_tier": tier}
    plan_chat.announce(conv, user_id, line, plan_id)
    return out


def effective_budget(plan_id: str) -> int:
    """The budget the plan is using right now: its own when someone set one, else everyone's combined profile
    budget (the same fallbacks the agent ranks with: members' median, the group norm, then $$)."""
    from app.db.models import PlanParticipant
    from app.services import resolution
    pid = _uuid(plan_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise PlanActionError("not_found", "Plan not found")
        if plan.budget_tier:
            return plan.budget_tier
        organizer = str(plan.organizer_id)
        members = [str(u) for u in s.scalars(select(PlanParticipant.user_id).where(
            PlanParticipant.plan_id == pid, PlanParticipant.user_id.is_not(None),
            PlanParticipant.response_status != "declined"))]
    return resolution.build_plan_profile(organizer, members)["budget"]["tier"]


def step_budget(plan_id: str, user_id: str, direction: str) -> dict:
    """One step cheaper or pricier than the budget in effect (the "Cheaper option" button). Saved on the plan like
    set_plan_budget, so it survives people joining or leaving."""
    if direction not in ("cheaper", "pricier"):
        raise PlanActionError("invalid", "direction must be cheaper or pricier")
    now = effective_budget(plan_id)
    tier = max(1, now - 1) if direction == "cheaper" else min(4, now + 1)
    return {**set_budget(plan_id, user_id, tier), "budget_tier": tier, "was": now}


def area_near_me(plan_id: str, user_id: str) -> dict:
    """The "Closer to me" button: the plan's area becomes the home area in this person's profile (set_area rules:
    anyone in the plan). Returns {"area": None} when they never saved one, so the app lets SeatAll ask instead."""
    from app.db.models import UserPreferences
    uid = _uuid(user_id)
    with session_scope() as s:
        prefs = s.scalar(select(UserPreferences).where(UserPreferences.user_id == uid)) if uid else None
        home = (prefs.home_area or "").strip() if prefs else ""
    if not home:
        return {"area": None, "changed": []}
    return {**set_area(plan_id, user_id, home), "area": home}

