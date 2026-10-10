"""Plan actions over HTTP. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from app.persistence import rsvp, votes
from app.persistence.plan_chat import HTTP_STATUS, PlanActionError
from app.persistence.votes import VoteError

router = APIRouter(prefix="/api/plans", tags=["plans"])
_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422, "conflict": 409}


class NewVote(BaseModel):
    option_id: str


class NewRsvp(BaseModel):
    status: str   # pending | accepted | declined


@router.post("/{plan_id}/votes")
def post_vote(plan_id: str, body: NewVote, user_id: str):
    try:
        return votes.cast_vote(plan_id, user_id, body.option_id)
    except VoteError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{plan_id}/rsvp")
def post_rsvp(plan_id: str, body: NewRsvp, user_id: str):
    try:
        return rsvp.set_rsvp(plan_id, user_id, body.status)
    except PlanActionError as exc:
        raise HTTPException(status_code=HTTP_STATUS[exc.kind], detail=exc.message)


@router.post("/{plan_id}/complete")
def complete_plan(plan_id: str, user_id: str, background: BackgroundTasks):
    """The organizer marks a booked plan as done; SeatAll then learns from it in the background."""
    from sqlalchemy import func
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.memory import consolidation
    from app.persistence.messages import _uuid

    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan not found")
        if uid is None or plan.organizer_id != uid:
            raise HTTPException(status_code=403, detail="Only the organizer can complete the plan")
        if plan.status != "booked":
            raise HTTPException(status_code=409, detail=f"A plan must be booked to complete it (it is {plan.status})")
        plan.status, plan.completed_at = "completed", func.now()
    background.add_task(_consolidate, plan_id)
    return {"status": "completed", "learning": True}


def _consolidate(plan_id: str) -> None:
    from app.memory import consolidation
    try:
        consolidation.consolidate_plan(plan_id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("consolidation failed for plan %s", plan_id)
