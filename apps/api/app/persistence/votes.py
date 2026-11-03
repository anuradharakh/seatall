"""Advisory voting on plan options (DATA_MODEL.md PlanVote, decision 2026-10-08).

One vote per participant, changeable. The option with the most votes leads (ties: every
tied option leads); only the organizer gets a Book button, and booking is not forced.
No deadline, no automatic booking.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import Conversation, Plan, PlanOption, PlanParticipant, PlanVote, User
from app.db.session import session_scope
from app.persistence import plan_chat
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
    people = _eligible(session, plan.id)
    eligible = {p.id for p in people}
    voted = set(session.scalars(select(PlanVote.participant_id).where(PlanVote.plan_id == plan.id))) & eligible
    # who a "Remind to vote" would reach: not voted yet, not the organizer (who sends it), not anyone who can't come
    waiting = sum(1 for p in people if p.id not in voted and p.user_id != plan.organizer_id)
    return {
        "plan_id": str(plan.id),
        "options": [{"option_id": str(o.id), "name": o.name, "votes": counts.get(o.id, 0)} for o in options],
        "leading_option_ids": [str(o.id) for o in options if top and counts.get(o.id, 0) == top],
        "voted": len(voted), "eligible": len(eligible),
        "all_voted": bool(eligible) and voted == eligible,
        "waiting": waiting,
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
        conv = plan_chat.conversation_id(s, plan)
        voter = s.get(User, uid).display_name
        changed = before != str(option.id)
    if changed and conv:
        save_message(str(conv), user_id, f"{voter} voted for {option.name}. {_headline(card)}", sender_type="system",
                     plan_id=plan_id, card=card, card_type="vote")
    return {**card, "my_vote": str(option.id)}


REMIND_EVERY_MINUTES = 60      # one vote reminder per plan an hour, so a tap twice never spams anyone
REMINDER_TEXT = "asked you to vote on the places"


def remind_to_vote(plan_id: str, user_id: str) -> dict:
    """The organizer's "Remind to vote" (Beste, 2026-10-25): a bell alert to each person in the plan who hasn't voted
    yet, and one line in the plan chat with counts only, never who. Organizer only; at most once an hour per plan."""
    from datetime import datetime, timedelta, timezone
    from app.db.models import Notification
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise VoteError("not_found", "Plan not found")
        if plan.organizer_id != uid:
            raise VoteError("forbidden", "Only the organizer can remind people to vote")
        if plan.status not in OPEN:
            raise VoteError("conflict", "This plan is no longer open for voting")
        card = summary(s, plan)
        if not card["options"]:
            raise VoteError("conflict", "There are no places to vote on yet")
        voted = set(s.scalars(select(PlanVote.participant_id).where(PlanVote.plan_id == plan.id)))
        waiting = [p.user_id for p in _eligible(s, plan.id) if p.id not in voted and p.user_id != uid]
        if not waiting:
            return {"reminded": 0, "voted": card["voted"], "eligible": card["eligible"], "message": "Everyone has voted."}
        # the hour counts from the last reminder since the plan last changed: a new time (which asks everyone again)
        # starts a new round, so people can be reminded straight away (Beste, 2026-11-02)
        last = s.scalar(select(func.max(Notification.created_at)).where(
            Notification.plan_id == plan.id, Notification.type == "reminder", Notification.body.contains(REMINDER_TEXT),
            Notification.created_at > plan.updated_at))
        wait = last + timedelta(minutes=REMIND_EVERY_MINUTES) - datetime.now(timezone.utc) if last else None
        if wait and wait.total_seconds() > 0:
            minutes = max(1, round(wait.total_seconds() / 60))
            raise VoteError("conflict", f"People were reminded recently; you can remind them again in {minutes} min.")
        name = s.get(User, uid).display_name
        from app.persistence.plan_edits import when_text
        what = plan.title or (f"the plan on {when_text(plan.start_at, plan.timezone)}" if plan.start_at else "your plan")
        plan_chat.notify(s, plan, "reminder", f"{name} {REMINDER_TEXT} for {what}.", actor=uid, only=waiting)
        conv = plan_chat.conversation_id(s, plan)
        line = (f"{name} reminded everyone who hasn't voted yet ({card['voted']} of {card['eligible']} "
                f"{'has' if card['voted'] == 1 else 'have'} voted).")
    plan_chat.announce(conv, user_id, line, plan_id)
    return {"reminded": len(waiting), "voted": card["voted"], "eligible": card["eligible"]}
