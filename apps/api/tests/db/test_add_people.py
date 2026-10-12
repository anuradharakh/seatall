"""S22b gate: adding someone in a private chat is confirmed first, and adding never silently drops anyone (no LLM).

Replays the bug: "lets add anu to this plan" in a private chat added her without asking what was meant.
Run with local Postgres up:  make test-db
"""

from sqlalchemy import select

from app.agents.tools import rank_venues, resolve_participants
from app.db.models import Plan, PlanParticipant
from app.db.session import session_scope
from scripts.seed import sid

SAM = str(sid("user", "sam"))
ANU = str(sid("user", "anu"))
ALBERTO = str(sid("user", "alberto"))
MAYA = str(sid("user", "maya"))
PRIYA = str(sid("user", "priya"))     # Sam's friends: Beste, Anu, Sam Chen, Priya
BESTE = str(sid("user", "beste"))
VENUES = [{"place_id": "ap-a", "name": "Alpha Bar", "address": "1 A St", "rating": 4.6}]


def _cfg(user, chat, shared=False):
    return {"configurable": {"user_id": user, "thread_id": chat, "shared": shared}}


def _people(chat):
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        return {str(u) for u in s.scalars(select(PlanParticipant.user_id).where(
            PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None)))} if plan else set()


def test_adding_someone_to_an_existing_plan_asks_first_and_changes_nothing(seeded):
    chat = "chat_add_1"
    rank_venues.func(venues=VENUES, config=_cfg(SAM, chat))                # "drinks tonight": Sam's plan
    asked = resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(SAM, chat))   # "add anu to this plan"
    assert asked["status"] == "needs_confirmation" and asked["resolved"] is False
    assert "invite Anu to this plan" in asked["question"] and "shared chat" in asked["question"]
    assert asked["invite"]["member_ids"] == [ANU]
    assert _people(chat) == {SAM}                                            # nothing happened yet

    done = resolve_participants.func(people_text="add Anu", person_names=["Anu"], confirm_invite=True, config=_cfg(SAM, chat))   # "yes"
    assert done["status"] == "resolved" and _people(chat) == {SAM, ANU}


def test_adding_more_people_keeps_everyone_already_in(seeded):
    chat = "chat_add_2"
    resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(SAM, chat))               # a new plan: no question
    assert _people(chat) == {SAM, ANU}
    resolve_participants.func(people_text="add Priya", person_names=["Priya"], confirm_invite=True, config=_cfg(SAM, chat))
    assert _people(chat) == {SAM, ANU, PRIYA}                              # Anu was not dropped by omission

    resolve_participants.func(exclude_names=["Anu"], config=_cfg(SAM, chat))   # "without Anu" still removes
    assert _people(chat) == {SAM, PRIYA}
    resolve_participants.func(people_text="just me and Beste", person_names=["Beste"], replace_people=True, confirm_invite=True, config=_cfg(SAM, chat))
    assert _people(chat) == {SAM, BESTE}                                      # "just me and Beste"


def test_naming_people_already_in_the_plan_does_not_ask_again(seeded):
    chat = "chat_add_3"
    resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(SAM, chat))
    again = resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(SAM, chat))
    assert again["status"] == "resolved" and _people(chat) == {SAM, ANU}


def test_group_chats_never_ask_everyone_there_already_sees_the_chat(seeded):
    chat = str(sid("group-chat", "dinner_duo"))                              # Alberto + Beste
    resolve_participants.func(people_text="", config=_cfg(ALBERTO, chat, shared=True))
    out = resolve_participants.func(people_text="add Maya", person_names=["Maya"], config=_cfg(ALBERTO, chat, shared=True))
    assert out["status"] == "resolved" and MAYA in _people(chat)
