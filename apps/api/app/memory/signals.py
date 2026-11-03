"""Learned signals: what people actually do, not what they say (MEMORY.md §4.1, §4.5, §4.6).

For each person, evidence from their votes, the options their plans chose, attendance and
private venue feedback becomes weighted signals in `user_signals`:

    likes:<place type>      e.g. likes:italian_restaurant
    does:<activity>         the kinds of outing they go on (plans.subcategory, the outing sheet's activity id,
                            set by routing): does:bar, does:activity_venue (2026-11-02)
    dislikes:<place type>   from a 👎 on a venue
    rejects:<reason>        why they turned a place down, in their own words ("too far", "no parking"; A5,
                            app/memory/turn_downs.py): no fixed list, the same meaning shares one phrase
    price_tier:<1-4>        the price level of venues they vote for / attend

Weight = points / (points + 3), where each piece of evidence adds points and loses half its
value every HALF_LIFE_DAYS. Recomputed from scratch each run, so it is idempotent and
deleted evidence disappears.
"""

import math
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import ActivityEvent, Plan, PlanOption, PlanParticipant, PlanVote, User, UserSignal, VenueFeedback
from app.db.session import session_scope

HALF_LIFE_DAYS = 180
POINTS = {"vote": 1.0, "chosen": 2.0, "attended": 3.0, "thumbs_up": 3.0, "thumbs_down": 3.0, "turned_down": 2.0}
MAX_WEIGHT = 0.999   # Numeric(4,3) column


def _age_factor(when: datetime, now: datetime) -> float:
    days = max(0.0, (now - when).total_seconds() / 86400)
    return 0.5 ** (days / HALF_LIFE_DAYS)


def _signals_for(option: PlanOption, polarity: int = 1) -> list[str]:
    kind = (option.snapshot or {}).get("type")
    out = []
    if kind:
        out.append(("likes:" if polarity > 0 else "dislikes:") + kind)
    if option.price_tier and polarity > 0:
        out.append(f"price_tier:{option.price_tier}")
    return out


def compute(session, user_id, now: datetime | None = None) -> dict[str, tuple[float, int, datetime]]:
    """signal -> (weight, evidence_count, last_seen_at) for one person."""
    now = now or datetime.now(timezone.utc)
    points: dict[str, float] = defaultdict(float)
    count: dict[str, int] = defaultdict(int)
    seen: dict[str, datetime] = {}

    def add(signal: str, kind: str, when: datetime):
        points[signal] += POINTS[kind] * _age_factor(when, now)
        count[signal] += 1
        seen[signal] = max(seen.get(signal, when), when)

    votes = session.execute(select(PlanVote, PlanOption).join(
        PlanParticipant, PlanParticipant.id == PlanVote.participant_id).join(
        PlanOption, PlanOption.id == PlanVote.option_id).where(PlanParticipant.user_id == user_id)).all()
    for vote, option in votes:
        for sig in _signals_for(option):
            add(sig, "vote", vote.updated_at)

    disliked_plans = set(session.scalars(select(VenueFeedback.plan_id).where(
        VenueFeedback.user_id == user_id, VenueFeedback.rating < 0)))
    chosen = session.execute(select(PlanParticipant, Plan, PlanOption).join(Plan, Plan.id == PlanParticipant.plan_id).join(
        PlanOption, PlanOption.id == Plan.selected_option_id).where(
        PlanParticipant.user_id == user_id, PlanParticipant.response_status == "accepted")).all()
    for part, plan, option in chosen:
        if plan.id in disliked_plans:          # going along, then a 👎: the 👎 is what they really think
            continue
        when = plan.start_at or plan.created_at
        for sig in _signals_for(option):
            add(sig, "attended" if part.attended else "chosen", when)

    # the kinds of outing they actually went on: done or booked plans whose time has passed, that they said yes to
    from datetime import timedelta
    went = session.execute(select(PlanParticipant, Plan).join(Plan, Plan.id == PlanParticipant.plan_id).where(
        PlanParticipant.user_id == user_id, PlanParticipant.response_status == "accepted", Plan.subcategory.is_not(None),
        Plan.status.in_(("booked", "completed")), Plan.start_at <= now - timedelta(hours=4))).all()
    for part, plan in went:
        if plan.id not in disliked_plans:
            add(f"does:{plan.subcategory}", "attended" if part.attended else "chosen", plan.start_at)

    feedback = session.execute(select(VenueFeedback, Plan, PlanOption).join(Plan, Plan.id == VenueFeedback.plan_id).join(
        PlanOption, PlanOption.id == Plan.selected_option_id).where(VenueFeedback.user_id == user_id)).all()
    for fb, plan, option in feedback:
        for sig in _signals_for(option, polarity=fb.rating):
            add(sig, "thumbs_up" if fb.rating > 0 else "thumbs_down", fb.created_at)

    # why they turned places down, in their own words (A5)
    from app.memory.turn_downs import TYPE
    for reason, when in session.execute(select(ActivityEvent.payload["reason"].astext, ActivityEvent.created_at).where(
            ActivityEvent.type == TYPE, ActivityEvent.actor_id == user_id)):
        if reason:
            add(f"rejects:{reason}", "turned_down", when)

    return {sig: (min(MAX_WEIGHT, pts / (pts + 3.0)), count[sig], seen[sig]) for sig, pts in points.items() if pts > 0}


def refresh(user_id=None, now: datetime | None = None) -> dict[str, int]:
    """Recompute signals for one person (or everyone); returns {user_id: signal count}."""
    result = {}
    with session_scope() as s:
        ids = [user_id] if user_id else list(s.scalars(select(User.id).where(User.status == "active")))
        for uid in ids:
            fresh = compute(s, uid, now)
            s.execute(delete(UserSignal).where(UserSignal.user_id == uid, UserSignal.signal.not_in(list(fresh) or [""])))
            for sig, (weight, n, last) in fresh.items():
                stmt = insert(UserSignal).values(user_id=uid, signal=sig, weight=round(weight, 3), evidence_count=n, last_seen_at=last)
                s.execute(stmt.on_conflict_do_update(index_elements=["user_id", "signal"], set_={
                    "weight": stmt.excluded.weight, "evidence_count": stmt.excluded.evidence_count,
                    "last_seen_at": stmt.excluded.last_seen_at, "updated_at": datetime.now(timezone.utc)}))
            result[str(uid)] = len(fresh)
    return result


def refresh_many(user_ids: list) -> None:
    for uid in user_ids:
        refresh(uid)


def lean(session, user_ids: list, min_weight: float = 0.3, top: int = 3) -> list[dict]:
    """How a set of people lean, as counts only ("2 of 3"), never per person."""
    ids = list(user_ids)
    rows = session.execute(select(UserSignal.signal, UserSignal.user_id).where(
        UserSignal.user_id.in_(ids), UserSignal.weight >= min_weight)).all()
    tally: dict[str, set] = defaultdict(set)
    for sig, uid in rows:
        tally[sig].add(uid)
    ranked = sorted(tally.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]
    return [{"signal": sig, "people": len(who), "of": len(ids)} for sig, who in ranked]
