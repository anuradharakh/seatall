"""The chat's "remind them to vote": the same action as the Remind to vote button (votes.remind_to_vote), organizer
only, and only when the organizer asks for it in their own message. No LLM.

Run with local Postgres up:  make test-db
"""

import uuid

from sqlalchemy import select

from app.agents import tools
from app.agents.runner import _step_for_tool
from app.db.models import Notification, Plan
from app.db.session import session_scope
from app.persistence import votes
from app.persistence.plans import record_participants
from scripts.seed import sid

ALBERTO, BESTE, ANU = (str(sid("user", h)) for h in ("alberto", "beste", "anu"))
VENUES = [{"place_id": "cr-a", "name": "Alpha", "address": "1 A St", "rating": 4.5},
          {"place_id": "cr-b", "name": "Beta", "address": "2 B St", "rating": 4.4}]


def cfg(chat, user, said):
    return {"configurable": {"user_id": user, "thread_id": chat, "chat_id": chat, "run": {"user_message": said}}}


def make_plan(chat):
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE, ANU])
    ranked = tools.rank_venues.func(venues=VENUES, config={"configurable": {"user_id": ALBERTO, "thread_id": chat}})
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))
    return plan_id, ranked["ranked_venues"][0]["option_id"]


def reminded(plan_id):
    with session_scope() as s:
        return sorted(str(n.user_id) for n in s.scalars(select(Notification).where(
            Notification.plan_id == uuid.UUID(plan_id), Notification.type == "reminder")))


def test_the_organizer_asking_sends_the_same_reminder_as_the_button(seeded):
    plan_id, alpha = make_plan("chat-remind-1")
    votes.cast_vote(plan_id, BESTE, alpha)
    out = tools.remind_to_vote.func(config=cfg("chat-remind-1", ALBERTO, "@SeatAll remind everyone to vote"))
    assert out == {"done": True, "reminded": 1, "voted": 1, "eligible": 3} and reminded(plan_id) == [ANU]
    assert _step_for_tool("remind_to_vote", out) == "Reminded 1 person to vote"
    again = tools.remind_to_vote.func(config=cfg("chat-remind-1", ALBERTO, "@SeatAll remind them again"))
    assert again["done"] is False and "again in" in again["message"]                  # the button's hour, too


def test_never_unasked_and_never_by_someone_else(seeded):
    plan_id, alpha = make_plan("chat-remind-2")
    unasked = tools.remind_to_vote.func(config=cfg("chat-remind-2", ALBERTO, "@SeatAll I vote for Alpha"))
    assert unasked["done"] is False and "didn't ask" in unasked["message"]
    other = tools.remind_to_vote.func(config=cfg("chat-remind-2", BESTE, "@SeatAll remind everyone to vote"))
    assert other["done"] is False and "Only the organizer" in other["message"]
    assert reminded(plan_id) == []
