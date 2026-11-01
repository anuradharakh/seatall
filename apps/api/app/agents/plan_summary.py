"""The opening summary of a plan's shared chat, built ONLY from the plan's own data.

When someone is invited from a private chat, the people invited need to know where the plan stands. Copying the
agent's private reply would carry whatever the organizer said there ("I'm so sad, I don't want to be alone") into
the group. So the summary never sees the conversation: it is assembled from the plan's fields (what, when, where,
budget, vibe), who is in it and how they answered, its options and what is still open. Nobody's profile
preferences are listed either; those stay aggregated inside the agent, as everywhere else.
"""

from app.agents import plan_status
from app.db.models import Plan, User
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.persistence.plan_edits import BUDGET_WORDS

STILL_OPEN = {
    plan_status.NO_OPTIONS: "a place",
    plan_status.NO_TIME: "a time",
    plan_status.PENDING_RSVPS: "who's in",
    plan_status.VOTES_MISSING: "everyone's vote",
    plan_status.VOTE_TIE: "a tie between the top picks",
    plan_status.OPEN_SUGGESTIONS: "a suggested change",
}


def _what(plan: Plan) -> str | None:
    return plan.title or plan.subcategory or plan.occasion or (plan.category if plan.category != "dining" else None)


def handoff_summary(plan_id: str) -> str | None:
    """The text that opens the shared chat (None if the plan is gone)."""
    pid = _uuid(plan_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            return None
        f = plan_status.facts(s, plan)
        host = s.get(User, plan.organizer_id).display_name
        what, area, budget, vibes = _what(plan), plan.area_preference, plan.budget_tier, list(plan.vibes or [])
        from sqlalchemy import select
        from app.db.models import PlanOption
        recommended = [(o.name, o.snapshot["recommended_by"]) for o in s.scalars(
            select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank))
            if (o.snapshot or {}).get("recommended_by")]

    lines = [f"{host} started this plan. Here's where it stands (just the plan details):", ""]
    if what:
        lines.append(f"• What: {what}")
    lines.append(f"• When: {f['when'] or 'not set yet'}")
    lines.append(f"• Where: {area or 'not set yet'}")
    if budget:
        lines.append(f"• Budget: {BUDGET_WORDS[budget]}")
    if vibes:
        lines.append(f"• Vibe: {', '.join(vibes)}")
    who = f"{f['rsvp']['participants']} invited, {f['rsvp']['accepted']} in"
    if f["rsvp"]["pending_names"]:
        who += f" (waiting on {', '.join(f['rsvp']['pending_names'])})"
    lines.append(f"• Who: {who}")
    options = [o["name"] for o in f["votes"]["options"]]
    if options:
        lines.append(f"• Options: {', '.join(options[:5])}{' and more' if len(options) > 5 else ''} (vote below)")
    for name, by in recommended:
        lines.append(f"• {' and '.join(by)} recommends: {name}")
    open_items = [STILL_OPEN[b] for b in plan_status.blockers(f) if b in STILL_OPEN]
    if open_items:
        lines += ["", "Still to decide: " + ", ".join(open_items) + "."]
    lines += ["", "Ask @SeatAll here anytime."]
    return "\n".join(lines)
