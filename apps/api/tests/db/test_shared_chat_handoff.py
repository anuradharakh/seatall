"""S22f gate: inviting someone from a private chat carries the conversation into the shared plan chat (scripted model,
no LLM). The people invited see where the plan stands, and the app is told which chat to continue in.

Replays the report: Beste invited Anu from her 1:1 chat, then had to go Home to find "Quartino", an empty chat.
Run with local Postgres up:  make test-db
"""

import uuid

from sqlalchemy import select

from app.agents import orchestrator, runner
from app.db.models import Conversation, Message, Plan
from app.db.session import session_scope
from scripts.seed import sid
from tests.db.test_plan_memory import ALPHA, BETA, ScriptedModel, call, env, say  # noqa: F401

BESTE, ANU = str(sid("user", "beste")), str(sid("user", "anu"))
CHAT = "chat_handoff_1"


def run_private(env, script, message):
    """One run in a PRIVATE chat (shared=False, as /chat/stream does); returns the result payload."""
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(ScriptedModel(script=list(script), seen=[]), env["saver"]))
    out = None
    for event, payload in runner.run_agent_stream(BESTE, CHAT, message, "America/Chicago", shared=False, persist=False):
        if event == "result":
            out = payload
    return out


def _plan_chat():
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        conv = s.scalar(select(Conversation.id).where(Conversation.plan_id == plan.id))
        msgs = list(s.scalars(select(Message).where(Message.conversation_id == conv).order_by(Message.id))) if conv else []
        return conv, [(m.sender_type, m.text, m.card_type, (m.card or {}).get("plan_id")) for m in msgs], str(plan.id)


def test_an_invite_carries_the_conversation_into_the_shared_chat(env):
    run_private(env, [call("rank_venues", venues=[ALPHA, BETA]), say("Alpha or Beta?")], "drinks tonight")
    asked = run_private(env, [call("resolve_participants", person_names=["Anu"]), say("Should I invite Anu?")],
                        "i want to invite anu")
    assert "shared_chat" not in asked                                    # only asked: nothing to move to yet

    done = run_private(env, [call("resolve_participants", person_names=["Anu"], confirm_invite=True),
                             call("rank_venues", venues=[ALPHA, BETA]),
                             say("Anu's invited. Still Alpha or Beta?")], "yes lets do it")
    conv, lines, plan_id = _plan_chat()
    assert done["shared_chat"] == {"conversation_id": str(conv), "with": ["Anu"]}       # the app offers the button

    kinds = [(sender, card_type) for sender, _, card_type, _ in lines]
    assert ("system", None) in kinds                                                    # "Beste invited Anu ..."
    agent = [line for line in lines if line[0] == "agent"]
    assert len(agent) == 1 and agent[0][1].startswith("Here's where the plan stands so far:")
    assert "Still Alpha or Beta?" in agent[0][1]
    assert agent[0][2] == "options" and agent[0][3] == plan_id                         # vote-able venue cards


def test_nothing_is_mirrored_from_a_group_chat(env):
    out = None
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(
        ScriptedModel(script=[call("resolve_participants", people_text=""), say("ok")], seen=[]), env["saver"]))
    for event, payload in runner.run_agent_stream(BESTE, str(sid("group-chat", "dinner_duo")), "@SeatAll plan", "America/Chicago",
                                                  shared=True, persist=False):
        if event == "result":
            out = payload
    assert "shared_chat" not in out
