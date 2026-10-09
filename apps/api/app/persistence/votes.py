"""Advisory voting on plan options (DATA_MODEL.md PlanVote, decision 2026-10-08).

One vote per participant, changeable. The option with the most votes leads (ties: every
tied option leads); only the organizer gets a Book button, and booking is not forced.
No deadline, no automatic booking.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.chat.service import ensure_plan_conversation
from app.db.models import Conversation, Plan, PlanOption, PlanParticipant, PlanVote, User
from app.db.session import session_scope
from app.persistence.messages import _uuid, save_message
from app.persistence.plans import OPEN


class VoteError(Exception):
    """`kind` is one of: not_found, forbidden, invalid, conflict."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def _eligible(session, plan_id: uuid.UUID) -> list[PlanParticipant]:
    return list(session.scalars(select(PlanParticipant).where(
        PlanParticipant.plan_id == plan_id, PlanParticipant.user_id.is_not(None),
        PlanParticipant.response_status != "declined")))


def summary(session, plan: Plan) -> dict:
    """Counts per option, who leads, and whether every eligible participant has voted."""
    options = list(session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)))
    counts = dict(session.execute(select(PlanVote.option_id, func.count()).where(PlanVote.plan_id == plan.id)
                                  .group_by(PlanVote.option_id)).all())
    top = max(counts.values(), default=0)
    eligible = {p.id for p in _eligible(session, plan.id)}
    voted = set(session.scalars(select(PlanVote.participant_id).where(PlanVote.plan_id == plan.id))) & eligible
    return {
        "plan_id": str(plan.id),
        "options": [{"option_id": str(o.id), "name": o.name, "votes": counts.get(o.id, 0)} for o in options],
        "leading_option_ids": [str(o.id) for o in options if top and counts.get(o.id, 0) == top],
        "voted": len(voted), "eligible": len(eligible),
        "all_voted": bool(eligible) and voted == eligible,
    }


def my_vote(session, plan_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    option = session.scalar(select(PlanVote.option_id).join(PlanParticipant, PlanParticipant.id == PlanVote.participant_id)
                            .where(PlanVote.plan_id == plan_id, PlanParticipant.user_id == user_id))
    return str(option) if option else None


def _headline(card: dict) -> str:
    leaders = [o for o in card["options"] if o["option_id"] in card["leading_option_ids"]]
    names = " and ".join(o["name"] for o in leaders)
    lead = f"Most popular: {names} ({leaders[0]['votes']} vote{'s' if leaders[0]['votes'] != 1 else ''})" if leaders else "No votes yet"
    return ("Everyone has voted. " if card["all_voted"] else f"{card['voted']} of {card['eligible']} voted. ") + lead


def _vote_conversation(session, plan: Plan) -> uuid.UUID | None:
    """Where a vote card is posted: the group chat the plan was made in (that is where its
    participants are reading), otherwise the plan's own thread (made once it has 2+ people)."""
    origin = _uuid(plan.thread_id)
    chat = session.get(Conversation, origin) if origin else None
    if chat is not None and chat.kind == "group":
        return chat.id
    ensure_plan_conversation(session, plan.id)
    session.flush()
    return session.scalar(select(Conversation.id).where(Conversation.plan_id == plan.id))


def cast_vote(plan_id: str, user_id: str, option_id: str) -> dict:
    """Record or change this participant's vote; posts a live vote card when counts change."""
    pid, uid, oid = _uuid(plan_id), _uuid(user_id), _uuid(option_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise VoteError("not_found", "Plan not found")
        me = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uid)) if uid else None
        if me is None or me.response_status == "declined":
            raise VoteError("forbidden", "Only participants who haven't declined can vote")
        if plan.status not in OPEN:
            raise VoteError("conflict", "This plan is no longer open for voting")
        option = s.get(PlanOption, oid) if oid else None
        if option is None or option.plan_id != plan.id:
            raise VoteError("invalid", "That option is not part of this plan")
        before = my_vote(s, plan.id, uid)
        if before != str(option.id):
            s.execute(insert(PlanVote).values(plan_id=plan.id, participant_id=me.id, option_id=option.id)
                      .on_conflict_do_update(index_elements=["plan_id", "participant_id"],
                                             set_={"option_id": option.id, "updated_at": func.now()}))
        card = summary(s, plan)
        conv = _vote_conversation(s, plan)
        voter = s.get(User, uid).display_name
        changed = before != str(option.id)
    if changed and conv:
        save_message(str(conv), user_id, f"{voter} voted for {option.name}. {_headline(card)}", sender_type="system",
                     plan_id=plan_id, card=card, card_type="vote")
    return {**card, "my_vote": str(option.id)}
