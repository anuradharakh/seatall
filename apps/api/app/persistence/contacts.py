"""Recent contacts: the people you most recently planned with (GR-16). Derived from plans, never stored."""

from sqlalchemy import func, select

from app.db.models import Plan, PlanParticipant, User
from app.db.session import session_scope
from app.persistence.messages import _uuid


def recent(user_id: str, limit: int = 8) -> list[dict]:
    me = _uuid(user_id)
    if me is None:
        return []
    with session_scope() as s:
        mine = select(PlanParticipant.plan_id).where(PlanParticipant.user_id == me)
        rows = s.execute(
            select(PlanParticipant.user_id, func.max(Plan.created_at).label("last"))
            .join(Plan, Plan.id == PlanParticipant.plan_id)
            .where(PlanParticipant.plan_id.in_(mine), PlanParticipant.user_id.is_not(None), PlanParticipant.user_id != me)
            .group_by(PlanParticipant.user_id).order_by(func.max(Plan.created_at).desc()).limit(limit)).all()
        names = {u.id: u.display_name for u in s.scalars(select(User).where(User.id.in_([r[0] for r in rows]), User.status == "active"))}
        return [{"user_id": str(uid), "name": names[uid]} for uid, _ in rows if uid in names]
