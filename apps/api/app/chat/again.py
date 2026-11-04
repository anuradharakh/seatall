""""Plan it again" on a past plan (decided by Beste 2026-11-03).

The button doesn't book or create anything. SeatAll says one line with what the plan was, worked out from the plan
record (the place, the weekday, the time, the party size):
  - a table or a picked place:  "Last time you did Aba for 2 on a Thursday at 6:30. Want me to find a table for the
    next few Thursdays?"
  - an event:                   "Last time you went to Acoustic Open Mic on a Thursday. Want me to look for
    something like it?"
  - never settled on a place:   "You never settled on a place — want me to pick up where you left off?" (the places
    people voted on go into the request, so the agent looks at those first)
Where it is said:
  - a group plan: posted in the group's chat. Like the plan offer (app/chat/offer.py), anyone in the chat who says
    yes within offer.WINDOW starts it and organizes; an @SeatAll reply instead gets the line as context.
  - a plan with no group (made in a private chat), or someone no longer in the group: their own private SeatAll
    chat, which the web opens with the line; their first reply goes to the agent with the line and the request
    (`private_message`), so a yes, a no or "Friday instead" all work. Nobody else hears anything until the agent's
    usual invite step.
Then the agent's normal flow takes over (find places, check tables, votes, the booking yes). Offers are kept in
activity_events (`plan_again_offered`; a yes as `plan_offer_accepted`, like the plan offer). Only someone in the
plan, only once the plan is past (`plans.is_past`) and not cancelled.
"""

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.db.models import ActivityEvent, Booking, Conversation, GroupMember, Plan, PlanOption, PlanParticipant, PlanVote, User
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence.messages import _uuid
from app.persistence.plan_chat import PlanActionError

log = logging.getLogger(__name__)

OFFERED = "plan_again_offered"


def _clock(dt: datetime) -> str:
    """6:30, or 7 for 7:00."""
    return dt.strftime("%I:%M").lstrip("0").removesuffix(":00")


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def context(session, plan: Plan, user_id: str) -> dict:
    """What SeatAll says (`line`) and what the agent is asked once someone says yes (`ask`)."""
    uid = _uuid(user_id)
    booking = session.scalar(select(Booking).where(Booking.plan_id == plan.id, Booking.status == "confirmed")
                             .order_by(Booking.created_at.desc()).limit(1))
    place = plan_store.plan_place(session, plan, booking)
    option = place["option"] if place["status"] in ("booked", "chosen") else None   # a vote leader was never settled
    start = booking.start_at if booking else plan.start_at
    local = start.astimezone(ZoneInfo(plan.timezone or "America/Chicago")) if start else None
    weekday, clock = (local.strftime("%A"), _clock(local)) if local else (None, None)
    party = (booking.party_size if booking else None) or plan.party_size
    others = [n for n in session.scalars(
        select(User.display_name).join(PlanParticipant, PlanParticipant.user_id == User.id)
        .where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id != uid)) if n]
    with_whom = " for the group" if plan.group_id else f" with {_names(others)}" if others else ""
    on, at = (f" on a {weekday}" if weekday else ""), (f" at {clock}" if clock else "")
    if option is not None and (option.snapshot or {}).get("kind") == "event":
        line = f"Last time you went to {option.name}{on}. Want me to look for something like it?"
        ask = f"Yes, plan it again{with_whom}: last time we went to {option.name}{on}. Find events like it."
    elif option is not None:
        size = f" for {party}" if party else ""
        nexts = f"the next few {weekday}s" if weekday else "the next few weeks"
        line = f"Last time you did {option.name}{size}{on}{at}. Want me to find a table for {nexts}?"
        ask = f"Yes, plan it again{with_whom}: {option.name}{size}{on}{at}, like last time. Find a table for one of {nexts}."
    else:
        line = "You never settled on a place — want me to pick up where you left off?"
        counts = dict(session.execute(select(PlanVote.option_id, func.count()).where(PlanVote.plan_id == plan.id)
                                      .group_by(PlanVote.option_id)).all())
        places = [f"{name} ({counts[oid]} {'vote' if counts[oid] == 1 else 'votes'})" if counts.get(oid) else name
                  for name, oid in session.execute(select(PlanOption.name, PlanOption.id)
                                                   .where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)).all()]
        when = f" It was for a {weekday}{at}." if weekday else ""
        considered = f" We were choosing between {_names(places)}; check those places first." if places else ""
        ask = f"Yes, pick up where we left off and start a new plan{with_whom}.{when}{considered}"
    return {"line": line, "ask": ask}


def _group_chat(session, plan: Plan, uid):
    """The group chat to post in: the plan's group's chat, when this person is still in the group; else None."""
    if plan.group_id is None or session.get(GroupMember, (plan.group_id, uid)) is None \
            or session.get(GroupMember, (plan.group_id, uid)).left_at is not None:
        return None
    return session.scalar(select(Conversation.id).where(Conversation.kind == "group", Conversation.group_id == plan.group_id))


def _past_plan(session, plan_id: str, user_id: str) -> Plan:
    plan = session.get(Plan, _uuid(plan_id)) if _uuid(plan_id) else None
    if plan is None:
        raise PlanActionError("not_found", "No such plan.")
    if session.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == plan.id,
                                                       PlanParticipant.user_id == _uuid(user_id))) is None:
        raise PlanActionError("forbidden", "Only people in this plan can plan it again.")
    if plan.status == "cancelled" or not plan_store.is_past(plan):
        raise PlanActionError("invalid", "Only a plan whose day has passed can be planned again.")
    return plan


def offer_again(plan_id: str, user_id: str) -> dict:
    """The "Plan it again" button. A group plan: SeatAll's line is posted in the group chat (once per WINDOW: a
    second tap while it waits posts nothing new). Otherwise the line for the person's private chat. Returns
    {where: "group" | "private", conversation_id (group), line}."""
    from app.chat import offer
    from app.persistence.messages import save_message
    with session_scope() as s:
        plan = _past_plan(s, plan_id, user_id)
        said = context(s, plan, user_id)
        chat = _group_chat(s, plan, _uuid(user_id))
        group_id = plan.group_id
    if chat is None:
        with session_scope() as s:
            s.add(ActivityEvent(plan_id=_uuid(plan_id), actor_type="user", actor_id=_uuid(user_id), type=OFFERED,
                                payload={"where": "private", "text": said["line"]}))
        return {"where": "private", "conversation_id": None, "line": said["line"]}
    waiting = pending(str(chat))
    if waiting is None or waiting.get("plan_id") != str(plan_id):
        posted = save_message(str(chat), user_id, said["line"], sender_type="agent")
        with session_scope() as s:
            s.add(ActivityEvent(plan_id=_uuid(plan_id), group_id=group_id, actor_type="user", actor_id=_uuid(user_id),
                                type=OFFERED, payload={"where": "group", "conversation_id": str(chat), "message_id": posted,
                                                       "plan_id": str(plan_id), "text": said["line"], "ask": said["ask"]}))
    log.info("plan again offered (plan=%s, chat=%s)", plan_id, chat)
    return {"where": "group", "conversation_id": str(chat), "line": said["line"], "window_minutes": int(offer.WINDOW.total_seconds() // 60)}


def pending(conversation_id: str, now: datetime | None = None) -> dict | None:
    """The "Plan it again" line still waiting for a yes in this group chat (within offer.WINDOW, not taken), or None."""
    from app.chat import offer
    now = now or datetime.now(timezone.utc)
    try:
        with session_scope() as s:
            last = s.scalar(select(ActivityEvent).where(
                ActivityEvent.type == OFFERED, ActivityEvent.payload["conversation_id"].astext == str(conversation_id))
                .order_by(ActivityEvent.id.desc()).limit(1))
            if last is None or now - last.created_at > offer.WINDOW:
                return None
            taken = s.scalar(select(ActivityEvent.id).where(ActivityEvent.type == offer.ACCEPTED,
                                                            ActivityEvent.payload["offer_id"].astext == str(last.id)))
            return None if taken else {"id": last.id, "group_id": last.group_id, "idea": None, **last.payload}
    except Exception:
        log.warning("could not read the plan-again line (conversation=%s)", conversation_id, exc_info=True)
        return None


def with_context(text: str, waiting: dict) -> str:
    """An @SeatAll reply to the waiting line: the agent is told what it had just offered."""
    return f'{text}\n\n(You had just said in this chat: "{waiting.get("text")}" If they want it: {waiting.get("ask")})'


def private_message(plan_id: str, user_id: str, text: str) -> tuple[str, str | None]:
    """The first reply in the private chat the button opened: (what the agent gets: the person's words with SeatAll's
    line and the request, worked out again here and never taken from the browser; the line). Their words alone and
    no line when the plan can't be planned again."""
    try:
        with session_scope() as s:
            plan = _past_plan(s, plan_id, user_id)
            said = context(s, plan, user_id)
    except PlanActionError:
        return text, None
    return f'{text}\n\n(You had just asked: "{said["line"]}" If they want it: {said["ask"]})', said["line"]


def private_turn(chat_id: str, plan_id: str, user_id: str, text: str) -> tuple[str, str | None]:
    """The private chat's first reply after the button (/chat/stream and the scenarios): SeatAll's line is kept in
    the chat, and the agent gets the reply with it as context. (what the agent gets, what is saved as their words)."""
    message, line = private_message(plan_id, user_id, text)
    if not line:
        return text, None
    from app.persistence.messages import save_message
    save_message(chat_id, user_id, line, sender_type="agent")
    return message, text
