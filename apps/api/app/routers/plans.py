"""Plan actions over HTTP. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.persistence import votes
from app.persistence.votes import VoteError

router = APIRouter(prefix="/api/plans", tags=["plans"])
_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422, "conflict": 409}


class NewVote(BaseModel):
    option_id: str


@router.post("/{plan_id}/votes")
def post_vote(plan_id: str, body: NewVote, user_id: str):
    try:
        return votes.cast_vote(plan_id, user_id, body.option_id)
    except VoteError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)
