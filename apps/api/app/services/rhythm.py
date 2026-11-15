"""How often a group (or two friends) usually go out, and whether they're overdue (docs/READINESS_PLAN.md C7, C11).

Two sources, no schema of their own:
- **stated**: the group's habit in `groups.recurring` ({"frequency": "weekly" | "biweekly" | "monthly", "day": "thu",
  "time": "19:00"}), set by its admin in Group info (or by the seed);
- **learned**: the usual gap between past outings, once there are at least MIN_OUTINGS of them.

A past outing is a plan whose time has gone by and that was booked or marked done (`completed`). A group is
**overdue** when its last outing is longer ago than its rhythm (with some slack) and nothing is being planned for it:
that's when Home says "SeatAll noticed". Pure functions over rows; the callers read the tables.
"""

from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import select

from app.db.models import Plan, PlanParticipant
from app.services import clock

FREQUENCIES = {"weekly": 7, "biweekly": 14, "monthly": 30}
DAYS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
MIN_OUTINGS = 3          # a learned rhythm needs at least this many past outings
SLACK = 1.25             # overdue only once the usual gap is passed by a quarter (a week late on a monthly group)
DONE = ("booked", "completed")
OPEN = ("draft", "planning", "ready_to_book", "booked")


def stated_label(recurring: dict | None) -> str | None:
    """"Thursdays", "every other Saturday", "monthly on Wednesdays", "weekly" … or None."""
    if not recurring or recurring.get("frequency") not in FREQUENCIES:
        return None
    day = DAYS.get((recurring.get("day") or "").lower())
    f = recurring["frequency"]
    if f == "weekly":
        return f"{day}s" if day else "weekly"
    if f == "biweekly":
        return f"every other {day}" if day else "every other week"
    return f"monthly on {day}s" if day else "monthly"


def learned_days(outings: list[datetime]) -> int | None:
    """The usual gap in days between outings (the median, so one long break doesn't skew it)."""
    days = sorted({o.date() for o in outings})
    if len(days) < MIN_OUTINGS:
        return None
    return max(1, round(median((b - a).days for a, b in zip(days, days[1:]))))


def learned_label(days: int) -> str:
    if days <= 9:
        return "about weekly"
    if days <= 18:
        return "about every two weeks"
    if days <= 45:
        return "about monthly" if days >= 24 else f"about every {round(days / 7)} weeks"
    return f"about every {round(days / 30)} months"


def summarize(outings: list[datetime], recurring: dict | None, has_open_plan: bool, now: datetime | None = None) -> dict:
    """The rhythm for one group or pair: what to call it, the last outing, and whether it's overdue."""
    now = now or datetime.now(timezone.utc)
    last = max(outings) if outings else None
    stated = stated_label(recurring)
    gap = FREQUENCIES.get((recurring or {}).get("frequency")) if stated else None
    learned = learned_days(outings)
    period = gap or learned
    since = (now - last).days if last else None
    overdue = bool(period and last and not has_open_plan and since > period * SLACK)
    return {
        "label": stated or (learned_label(learned) if learned else None),
        "source": "stated" if stated else "learned" if learned else None,
        "period_days": period, "outings": len(outings),
        "last_at": last.isoformat() if last else None, "days_since": since,
        "overdue": overdue,
    }


def past_outings(session, *, group_id=None, user_ids=None) -> list[datetime]:
    """When a group's (or, with `user_ids`, every one of these people's shared) past outings happened."""
    return [start for _, start in past_outing_plans(session, group_id=group_id, user_ids=user_ids)]


def past_outing_plans(session, *, group_id=None, user_ids=None) -> list[tuple]:
    """(plan id, start) of those outings."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=4)
    q = select(Plan.id, Plan.start_at).where(Plan.status.in_(DONE), Plan.start_at.is_not(None), Plan.start_at <= cutoff)
    if group_id is not None:
        q = q.where(Plan.group_id == group_id)
    rows = session.execute(q).all()
    if user_ids:
        went = {}
        for pid, uid in session.execute(select(PlanParticipant.plan_id, PlanParticipant.user_id).where(
                PlanParticipant.plan_id.in_([r[0] for r in rows]), PlanParticipant.user_id.in_(user_ids),
                PlanParticipant.response_status != "declined")):
            went.setdefault(pid, set()).add(uid)
        rows = [r for r in rows if went.get(r[0], set()) >= set(user_ids)]
    return [(r[0], r[1]) for r in rows]


def last_outings(session, group_id, limit: int = 3) -> list[dict]:
    """The group's most recent past outings that settled on a place (booked or picked), newest first: {place, when,
    party} with `when` in the plan's own zone ("Wed Oct 28, 6:30 PM"). For "same as last time" (agent edge cases,
    2026-11-04): the kinds of outing alone didn't say where."""
    from zoneinfo import ZoneInfo
    from app.db.models import Booking
    from app.persistence import plans as plan_store
    ids = [pid for pid, _ in sorted(past_outing_plans(session, group_id=group_id), key=lambda r: r[1], reverse=True)]
    out = []
    for plan in (session.get(Plan, pid) for pid in ids):
        booking = session.scalar(select(Booking).where(Booking.plan_id == plan.id, Booking.status == "confirmed")
                                 .order_by(Booking.created_at.desc()).limit(1))
        place = plan_store.plan_place(session, plan, booking)
        if place["status"] not in ("booked", "chosen") or place["option"] is None:
            continue
        local = (booking.start_at if booking else plan.start_at).astimezone(ZoneInfo(plan.timezone or "America/Chicago"))
        out.append({"place": place["option"].name, "when": f"{clock.day_text(local)}, {clock.clock_text(local)}".replace(":00 ", " "),
                    "party": (booking.party_size if booking else None) or plan.party_size})
        if len(out) == limit:
            break
    return out


def group_has_open_plan(session, group_id) -> bool:
    """Something is being planned for the group (a forgotten, stale draft doesn't count: the group is still quiet)."""
    from app.persistence.plans import _stale_clause
    cutoff = datetime.now(timezone.utc) - timedelta(hours=4)
    return session.scalar(select(Plan.id).where(Plan.group_id == group_id, Plan.status.in_(OPEN),
                                                (Plan.start_at.is_(None)) | (Plan.start_at > cutoff), ~_stale_clause()).limit(1)) is not None


def usual_outings(session, group_id, top: int = 3) -> list[dict]:
    """What a group usually does: the kinds of outing (plans.subcategory) of its past outings, most often first."""
    from collections import Counter
    from app.registry import outings as sheet
    ids = [pid for pid, _ in past_outing_plans(session, group_id=group_id)]
    kinds = Counter(k for k in session.scalars(select(Plan.subcategory).where(Plan.id.in_(ids), Plan.subcategory.is_not(None)))) if ids else Counter()
    out = []
    for key, n in kinds.most_common(top):
        o = sheet.lookup(key)
        if o is not None:
            out.append({"key": key, "name": o.name, "count": n})
    return out


def for_group(session, group) -> dict:
    """The rhythm of one group, from its stated habit, its past outings and its last meetup, and what it usually does."""
    outings = past_outings(session, group_id=group.id) + ([group.last_meetup_at] if group.last_meetup_at else [])
    return {**summarize(outings, group.recurring, group_has_open_plan(session, group.id)), "usually": usual_outings(session, group.id)}
