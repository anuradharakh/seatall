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


# ── S22c: the person added is told, and so is the one adding them ─────────────
def _alerts(user, kind="invited"):
    from app.db.models import Notification
    import uuid as _u
    with session_scope() as s:
        return list(s.scalars(select(Notification.body).where(Notification.user_id == _u.UUID(user), Notification.type == kind)))


def _plan_chat_lines(chat):
    from app.db.models import Conversation, Message
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        conv = s.scalar(select(Conversation.id).where(Conversation.plan_id == plan.id))
        return conv, list(s.scalars(select(Message.text).where(Message.conversation_id == conv, Message.sender_type == "system")))


def test_the_invited_person_gets_an_alert_and_the_plan_chat_says_so(seeded):
    chat = "chat_add_invite_1"
    before = len(_alerts(ANU))
    rank_venues.func(venues=VENUES, config=_cfg(SAM, chat))
    resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(SAM, chat))      # asked: no alert yet
    assert len(_alerts(ANU)) == before
    done = resolve_participants.func(people_text="add Anu", person_names=["Anu"], confirm_invite=True, config=_cfg(SAM, chat))

    assert done["invited"] == ["Anu"] and "plan chat you now share" in done["plan_chat"] and done["plan_chat_id"]
    alerts = _alerts(ANU)
    assert len(alerts) == before + 1 and alerts[-1].startswith("Sam invited you to")
    conv, lines = _plan_chat_lines(chat)
    assert conv is not None and "Sam invited Anu to this plan." in lines
    assert not any("invited you" in a for a in _alerts(SAM))                            # the organizer isn't alerted

    again = resolve_participants.func(people_text="add Anu", person_names=["Anu"], config=_cfg(SAM, chat))
    assert again["invited"] == [] and len(_alerts(ANU)) == before + 1                   # already in: no second invite


def test_group_chat_plans_send_no_invites(seeded):
    chat = str(sid("group-chat", "dinner_duo"))
    before = len(_alerts(MAYA))
    resolve_participants.func(people_text="", config=_cfg(ALBERTO, chat, shared=True))
    out = resolve_participants.func(people_text="add Maya", person_names=["Maya"], config=_cfg(ALBERTO, chat, shared=True))
    assert out["invited"] == [] and len(_alerts(MAYA)) == before


def test_the_thinking_step_names_who_was_invited():
    from app.agents.runner import _step_for_tool
    assert _step_for_tool("resolve_participants", {"resolved": True, "invited": ["Anu"], "member_count": 2}) == "Invited Anu"
    assert _step_for_tool("resolve_participants", {"resolved": True, "group_name": None, "member_count": 2}) == \
        "Resolved who's coming (2 members)"


# ── Regression: "i want to add anu too" (the model passed person_names only) ──
def test_a_name_given_only_in_person_names_is_found_not_dropped(seeded):
    """The real call was resolve_participants(person_names=["Anu"]) with no people_text: it used to come back
    "solo" with Anu silently gone, and the model then invented "Anu (ID: 123) / (ID: 456) / (ID: 789)"."""
    beste_chat = "chat_add_names_only"
    rank_venues.func(venues=VENUES, config=_cfg(BESTE, beste_chat))
    asked = resolve_participants.func(person_names=["Anu"], config=_cfg(BESTE, beste_chat))
    assert asked["status"] == "needs_confirmation" and asked["invite"]["member_ids"] == [ANU]
    done = resolve_participants.func(person_names=["Anu"], confirm_invite=True, config=_cfg(BESTE, beste_chat))
    assert done["status"] == "resolved" and ANU in done["member_ids"]


def test_two_friends_with_one_first_name_are_told_apart_by_surname_and_handle_never_ids(seeded):
    import re
    out = resolve_participants.func(person_names=["Sam"], config=_cfg(BESTE, "chat_add_two_sams"))
    assert out["status"] == "needs_clarification"
    labels = [o["label"] for o in out["clarify"]["options"]]
    assert sorted(labels) == ["Sam Chen (@samchen)", "Sam Rivera (@sam)"]                # real people, real surnames
    assert not re.search(r"[0-9a-f]{8}-", out["clarify"]["question"])                    # no ids in what is asked
