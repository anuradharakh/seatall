"""Nearby places with a table, for the plan screen's "Suggest a different place" (docs/READINESS_PLAN.md C14).

The same search and ranking the agent's scout_venues uses (Google Places, ranked for the plan's people, the top ones
checked at the booking service), near the plan's area, else the leading place, for the plan's day, time and party
size. Unlike the agent's tool, nothing is saved by looking: a place becomes a plan option only when someone picks it
(`pick`), added after the plan's other options; a guest's pick also suggests it to the organizer, who decides. Only
for an outing booked as a table (a restaurant or bar plan, or one whose kind isn't known yet).
"""

import uuid
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.db.models import Plan, PlanOption, PlanParticipant
from app.db.session import session_scope
from app.persistence import plan_suggestions, votes
from app.persistence.plan_chat import PlanActionError
from app.persistence.plans import OPEN, _tier
from app.registry import outings
from app.services import resolution, venue_scout

BUDGET_TARGET = {1: 15, 2: 35, 3: 60, 4: 100}       # the same targets scout_venues ranks by


def _member_plan(s, plan_id: str, user_id: str) -> Plan:
    try:
        pid, uid = uuid.UUID(str(plan_id)), uuid.UUID(str(user_id))
    except ValueError:
        raise PlanActionError("not_found", "Plan not found") from None
    plan = s.get(Plan, pid)
    me = s.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid)) if plan else None
    if plan is None or me is None:
        raise PlanActionError("forbidden", "Only people in the plan can look for places for it")
    if plan.status not in OPEN:
        raise PlanActionError("conflict", "This plan isn't choosing a place any more")
    return plan


def takes_tables(plan: Plan) -> bool:
    """A restaurant or bar plan (booked as a table), or one whose kind of outing isn't known yet."""
    o = outings.lookup(plan.subcategory)
    return o is None or "table" in (o.how_to_book or "")


def _where(s, plan: Plan) -> str:
    if plan.area_preference:
        return f"restaurants in {plan.area_preference}"
    summary = votes.summary(s, plan)
    leading = summary.get("leading_option_ids") or []
    lead = s.get(PlanOption, uuid.UUID(leading[0])) if leading and summary.get("voted") else None
    if lead is None:
        lead = s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank).limit(1))
    return f"restaurants near {lead.area}" if lead is not None and lead.area else "restaurants in Chicago"


def find(plan_id: str, user_id: str, search=None) -> dict:
    """{status, query, date, time, party_size, venues: [{place_id, name, address, rating, price_level, table_check}]}."""
    from app.agents.tools import _find_places
    with session_scope() as s:
        plan = _member_plan(s, plan_id, user_id)
        if not takes_tables(plan):
            return {"status": "not_a_table_outing", "venues": [],
                    "message": "This outing isn't booked as a table: ask @SeatAll in the chat for other places."}
        query = _where(s, plan)
        members = [str(u) for u in s.scalars(select(PlanParticipant.user_id).where(
            PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None),
            PlanParticipant.response_status != "declined").order_by(PlanParticipant.created_at))]
        have = set(s.scalars(select(PlanOption.external_id).where(PlanOption.plan_id == plan.id)))
        local = plan.start_at.astimezone(ZoneInfo(plan.timezone or "America/Chicago")) if plan.start_at else None
        day, want = (local.date().isoformat(), local.strftime("%H:%M")) if local else (None, None)
        party = plan.party_size or len(members) or None
        budget = plan.budget_tier
    profile = resolution.build_plan_profile(members[0], members, plan_budget=budget) if members else {}
    wanted = {"cuisines": [str(c).lower() for c in profile.get("cuisines_ranked", [])],
              "dietary": [str(d).lower() for d in profile.get("dietary_must_accommodate", [])],
              "avoid": [str(c).lower() for c in profile.get("cuisines_avoid", [])],
              "budget_target": BUDGET_TARGET.get((profile.get("budget") or {}).get("tier"))}
    results = (search or _find_places)(query)
    if results is None:
        return {"status": "search_unavailable", "venues": [], "message": "The place search isn't answering right now."}
    found = venue_scout.scout([r for r in results if r.get("place_id") not in have], wanted, day, party, want)
    keep = ("place_id", "name", "address", "rating", "price_level", "types", "website", "table_check", "availability_status")
    venues = [{k: v.get(k) for k in keep if k in v} for v in found.venues]
    for v in venues:
        if isinstance(v.get("table_check"), dict):
            v["table_check"]["party"] = party
    return {"status": found.status, "query": query, "date": day, "time": want, "party_size": party, "venues": venues}


def pick(plan_id: str, user_id: str, place_id: str, search=None) -> dict:
    """Add one of the found places to the plan (after its other options); a guest's pick is also suggested to the
    organizer. The place is looked up again here (never taken from the browser), so only a real search result is
    saved. Returns {option_id, name, suggested}."""
    ext = str(place_id or "").strip()
    venue = next((v for v in find(plan_id, user_id, search)["venues"] if v.get("place_id") == ext), None) if ext else None
    if venue is None:
        raise PlanActionError("conflict", "That place isn't among the nearby places any more: look again")
    with session_scope() as s:
        plan = _member_plan(s, plan_id, user_id)
        opt = s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id, PlanOption.source == "google_places",
                                                PlanOption.external_id == ext))
        if opt is None:
            last = s.scalar(select(func.max(PlanOption.rank)).where(PlanOption.plan_id == plan.id)) or 0
            snapshot = {k: v for k, v in venue.items() if k not in ("table_check", "availability_status", "option_id")}
            opt = PlanOption(plan_id=plan.id, source="google_places", external_id=ext, name=venue["name"],
                             area=venue.get("address"), price_tier=_tier(venue.get("price_level")), rank=last + 1,
                             match_score=Decimal("0"), match_reasons=[], snapshot={**snapshot, "found_for_area": None,
                                                                                    "picked_nearby": True})
            s.add(opt)
            plan.version += 1                            # the options people are looking at changed
            s.flush()
        option_id, organizer = str(opt.id), str(plan.organizer_id)
    suggested = False
    if organizer != str(user_id):
        plan_suggestions.create(plan_id, user_id, "venue", None, option_id, None)
        suggested = True
    return {"option_id": option_id, "name": venue["name"], "suggested": suggested}
