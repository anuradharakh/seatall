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
CHAT_PRIVATE = "chat_handoff_private"


def run_private(env, script, message, chat=CHAT):
    """One run in a PRIVATE chat (shared=False, as /chat/stream does); returns the result payload."""
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(ScriptedModel(script=list(script), seen=[]), env["saver"]))
    out = None
    for event, payload in runner.run_agent_stream(BESTE, chat, message, "America/Chicago", shared=False, persist=False):
        if event == "result":
            out = payload
    return out


def _plan_chat(chat=CHAT):
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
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
    assert len(agent) == 1 and agent[0][1].startswith("Beste started this plan. Here's where it stands")
    assert "Still Alpha or Beta?" not in agent[0][1]                                   # the private reply is NOT copied
    assert "• Options: Alpha, Beta (vote below)" in agent[0][1] and "waiting on Anu" in agent[0][1]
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


def test_nothing_personal_said_in_the_private_chat_reaches_the_shared_chat(env):
    """The organizer confides something in private, and the agent's private reply echoes it: neither may be
    shown to the people invited. The summary is built from the plan's data, so it cannot carry either."""
    c = CHAT_PRIVATE
    run_private(env, [call("rank_venues", venues=[ALPHA, BETA]),
                      say("I'm sorry you're feeling sad. A cosy bar could help: Alpha or Beta?")],
                "I'm so sad today, I don't want to be alone. Find somewhere for drinks", chat=c)
    run_private(env, [call("set_plan_budget", tier=1), say("Keeping it cheap.")], "cheaper option", chat=c)
    run_private(env, [call("resolve_participants", person_names=["Anu"], confirm_invite=True),
                      say("Anu's invited. Since you're feeling sad, I kept it cosy.")], "yes invite anu", chat=c)

    _, lines, _ = _plan_chat(c)
    shown = " ".join(text or "" for _, text, _, _ in lines).lower()
    for private in ("sad", "alone", "sorry", "feeling", "cosy"):
        assert private not in shown, private
    assert "budget: $ (cheap)" in shown                                                 # what was asked for, as plan data


def test_seatall_writes_the_invite_line_and_the_model_is_not_told_to(env):
    """Found in the scenario traces: the tool told the model "Tell the person ... they got an invite", and the model
    did just that and ended its turn before the plan's next step (checking calendars). Now code writes the line, and
    the tool result only says not to repeat it. The line also no longer claims the private reply is in the plan chat."""
    script = [call("resolve_participants", person_names=["Anu"]), say("Let me check everyone's calendars next.")]
    model = ScriptedModel(script=list(script), seen=[])
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(model, env["saver"]))
    out = None
    for event, payload in runner.run_agent_stream(BESTE, "chat_handoff_line", "dinner with anu friday", "America/Chicago",
                                                  shared=False, persist=False):
        if event == "result":
            out = payload
    assert out["reply"] == ("I invited Anu, and you now share a plan chat where you can all carry on.\n\n"
                            "Let me check everyone's calendars next.")
    tool_result = next(m.content for m in model.seen[1] if m.__class__.__name__ == "ToolMessage")
    assert "Tell the person" not in tool_result and "carry on with the plan" in tool_result
    assert "also posted" not in out["reply"]


def test_the_invite_line_names_everyone():
    assert runner.invite_line(["Minhae", "Anu"]).startswith("I invited Minhae and Anu,")
    assert runner.invite_line(["A", "B", "C"]).startswith("I invited A, B and C,")
