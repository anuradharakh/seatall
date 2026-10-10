"""People described in chat who are not on SeatAll ("Lena is vegan") — stored on the plan, not in memory.

Each becomes a `guests` row plus a `plan_participants` row whose `plan_prefs` hold what was said
(DATA_MODEL: guests belong to one plan; their data is deleted 30 days after it, S19). Nothing is
shared across plans, and no contact details are ever stored.
"""

import logging

from sqlalchemy import select

from app.db.models import Guest, PlanParticipant
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.persistence.plans import current_plan, ensure_plan

log = logging.getLogger(__name__)
MAX_NAME = 50          # guests.display_name constraint
TIER_DOLLARS = {1: 15, 2: 35, 3: 60, 4: 100}


def _merge(prefs: dict, g: dict) -> dict:
    """Fold one statement into the stored preferences (lists accumulate, a budget replaces)."""
    out = dict(prefs or {})
    for src, dst in (("cuisines", "cuisines_like"), ("dietary", "dietary"), ("avoid", "cuisines_dislike")):
        have = list(out.get(dst) or [])
        out[dst] = have + [v for v in (g.get(src) or []) if v not in have]
    if g.get("budget_per_person"):
        out["budget_per_person"] = g["budget_per_person"]
    return out


def save(thread_id: str, speaker_id: str, guests: list[dict], plan_id: str | None = None, on_plan=None) -> None:
    """Remember what the speaker said about these people, for this chat's plan. Best effort."""
    uid = _uuid(speaker_id)
    if not guests or uid is None:
        return
    try:
        with session_scope() as s:
            plan = ensure_plan(s, thread_id, speaker_id, None, plan_id)
            if plan is None:
                return
            if on_plan:
                on_plan(str(plan.id))
            existing = {
                (g.display_name or "").strip().lower(): (g, p)
                for g, p in s.execute(select(Guest, PlanParticipant).join(PlanParticipant, PlanParticipant.guest_id == Guest.id)
                                      .where(PlanParticipant.plan_id == plan.id))
            }
            for g in guests:
                name = (g.get("name") or "").strip()[:MAX_NAME]
                if not name:
                    continue
                pair = existing.get(name.lower())
                if pair is None:
                    guest = Guest(display_name=name, invited_by=uid)
                    s.add(guest)
                    s.flush()
                    part = PlanParticipant(plan_id=plan.id, guest_id=guest.id, response_status="pending",
                                           invited_by=uid, plan_prefs_source="stated_by_friend", plan_prefs={})
                    s.add(part)
                    existing[name.lower()] = (guest, part)
                else:
                    guest, part = pair
                    guest.display_name = name                      # keep the latest casing
                part.plan_prefs = _merge(part.plan_prefs, g)
    except Exception:
        log.exception("could not save chat-described people (thread=%s)", thread_id)


def records(thread_id: str, names: list[str] | None = None, plan_id: str | None = None) -> list[dict]:
    """The stored people for this chat's plan, as {name, cuisines, dietary, avoid, budget_per_person}."""
    wanted = None if names is None else {(n or "").strip().lower() for n in names}
    with session_scope() as s:
        plan = current_plan(s, thread_id, plan_id)
        if plan is None:
            return []
        rows = s.execute(select(Guest, PlanParticipant).join(PlanParticipant, PlanParticipant.guest_id == Guest.id)
                         .where(PlanParticipant.plan_id == plan.id).order_by(PlanParticipant.created_at))
        out = []
        for guest, part in rows:
            if wanted is not None and guest.display_name.strip().lower() not in wanted:
                continue
            p = part.plan_prefs or {}
            out.append({"name": guest.display_name, "cuisines": list(p.get("cuisines_like") or []),
                        "dietary": list(p.get("dietary") or []), "avoid": list(p.get("cuisines_dislike") or []),
                        "budget_per_person": p.get("budget_per_person") or TIER_DOLLARS.get(p.get("budget_tier"))})
        return out
