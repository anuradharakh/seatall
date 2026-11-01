"""Option A: the agent's memory is per plan, the plan is chosen by the server, and context is rebuilt from the database.

The real ReAct agent, real tools, real Postgres and a real checkpointer run here; only the model is
a script, so what it is shown and which thread it uses can be checked. No LLM needed.
Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timezone
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy import select

from app.agents import orchestrator, plan_context, runner
from app.db.models import Booking, Plan, PlanOption, PlanParticipant, PlanSuggestion, UserPreferences
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence.checkpoint import SCHEMA, make_checkpointer, setup_tables
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))


class ScriptedModel(BaseChatModel):
    """Answers with the next scripted message and remembers what it was shown."""
    script: list[Any] = []
    seen: list[Any] = []

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=self.script.pop(0))])

    def bind_tools(self, tools, **kwargs):
        return self

    @property
    def _llm_type(self):
        return "scripted"


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"c-{uuid.uuid4().hex[:8]}"}])


def say(text):
    return AIMessage(content=text)


@pytest.fixture(scope="module")
def env(seeded, test_db_url):
    setup_tables(test_db_url)
    saver = make_checkpointer(test_db_url)
    mp = pytest.MonkeyPatch()
    yield {"saver": saver, "mp": mp}
    mp.undo()
    import psycopg
    from app.persistence.checkpoint import _conninfo
    with psycopg.connect(_conninfo(test_db_url), autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


def run(env, script, message="hi", chat=CHAT, user=ALBERTO, plan_id=None):
    """One agent run with the scripted model; returns (final result payload, the model, the agent)."""
    model = ScriptedModel(script=list(script), seen=[])
    agent = orchestrator.build_agent(model, env["saver"])
    env["mp"].setattr(runner, "agent", agent)
    result = None
    for event, payload in runner.run_agent_stream(user, chat, message, "America/Chicago", shared=True, persist=False, plan_id=plan_id):
        if event == "result":
            result = payload
    return result, model, agent


def thread(agent, key):
    return agent.get_state({"configurable": {"thread_id": key}}).values.get("messages", [])


def texts(msgs):
    return [m.content for m in msgs if isinstance(m.content, str)]


def plans_of(chat=CHAT):
    with session_scope() as s:
        return list(s.scalars(select(Plan).where(Plan.thread_id == chat).order_by(Plan.created_at)))


def options_of(plan_id):
    with session_scope() as s:
        return [o.name for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == uuid.UUID(plan_id)).order_by(PlanOption.rank))]


ALPHA = {"place_id": "pm-a", "name": "Alpha", "address": "1 A St", "rating": 4.6}
BETA = {"place_id": "pm-b", "name": "Beta", "address": "2 B St", "rating": 4.2}


def test_the_first_run_uses_the_chats_memory_and_creates_the_plan_the_rest_of_the_run_follows(env):
    result, model, agent = run(env, [call("resolve_participants", people_text=""), call("rank_venues", venues=[ALPHA]), say("Found Alpha")],
                               "@SeatAll find dinner")
    (plan,) = plans_of()
    assert result["plan_id"] == str(plan.id)                                   # the run ended on the plan it created
    assert options_of(result["plan_id"]) == ["Alpha"]                          # rank_venues wrote to THAT plan
    assert len(thread(agent, CHAT)) > 0                                        # no plan at the start: the chat's memory was used
    carried = texts(thread(agent, str(plan.id)))
    assert any("find dinner" in t for t in carried) and "Found Alpha" in carried   # the turn that created the plan was carried into its memory
    first_prompt = model.seen[0][0].content
    assert "This chat has no plan yet" in first_prompt
    assert "option_id" in model.seen[2][0].content and "Alpha" in model.seen[2][0].content   # by the last step the block shows the new plan


def test_the_next_run_uses_the_plans_own_memory_and_is_told_the_plans_real_state(env):
    (plan,) = plans_of()
    result, model, agent = run(env, [say("Which one?")], "what are the options?")
    assert result["plan_id"] == str(plan.id)
    mine = texts(thread(agent, str(plan.id)))
    assert mine[-1] == "Which one?" and "Found Alpha" in mine                  # this turn is in the plan's thread, after the one that created it
    block = model.seen[0][0].content
    with session_scope() as s:
        option = s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id))
    assert "authoritative" in block and str(plan.id) in block
    assert f"option_id {option.id}" in block and "Alpha" in block              # the ids the booking tools need are in the block
    assert "Alberto [organizer]: accepted" in block and "You are talking with Alberto, the organizer" in block


def test_a_new_plan_starts_with_a_clean_memory_and_the_old_one_is_not_mixed_in(env):
    (old,) = plans_of()
    with session_scope() as s:
        s.get(Plan, old.id).status = "booked"                                  # the first plan is done
    result, model, agent = run(env, [call("resolve_participants", people_text=""), call("rank_venues", venues=[BETA]), say("Found Beta")],
                               "@SeatAll plan another dinner")
    new_id = result["plan_id"]
    assert new_id != str(old.id) and len(plans_of()) == 2
    assert options_of(new_id) == ["Beta"] and options_of(str(old.id)) == ["Alpha"]      # nothing leaked between plans

    result2, model2, agent2 = run(env, [say("ok")], "which date?")
    assert result2["plan_id"] == new_id
    mine = texts(thread(agent2, new_id))
    assert "Found Beta" in mine and "ok" in mine                               # the new plan's memory: the turn that created it, then this one
    assert "Found Alpha" not in mine                                           # …and nothing from the earlier plan
    block = model2.seen[0][0].content
    assert "Beta" in block and "Alpha" not in block.split("Other plans")[0]    # this plan's options only…
    assert "Other plans in this chat" in block and str(old.id) in block        # …with the old plan listed so it can be reached


def test_old_turns_are_trimmed_but_the_newest_message_always_gets_through(env):
    (_, plan) = plans_of()
    key = str(plan.id)
    history = []
    for i in range(40):
        history += [HumanMessage(f"question {i}"), AIMessage(f"answer {i}")]
    _, _, agent = run(env, [say("seed")], "seed")                               # make sure the thread exists
    agent.update_state({"configurable": {"thread_id": key}}, {"messages": history})
    _, model, _ = run(env, [say("done")], "the newest question")
    shown = [m for m in model.seen[0] if not isinstance(m, SystemMessage)]
    assert len(shown) <= orchestrator.CONTEXT_MESSAGES and isinstance(shown[0], HumanMessage)
    assert shown[-1].content.endswith("the newest question") and "question 0" not in str([m.content for m in shown])


def test_the_default_plan_is_the_open_one_and_a_booked_one_can_be_switched_to(env):
    old, new = plans_of()                                                      # `old` is booked, `new` is being planned
    with session_scope() as s:
        assert str(plan_store.current_plan(s, CHAT).id) == str(new.id)          # open beats booked
        assert plan_store.current_plan(s, CHAT, str(old.id)).id == old.id       # but an explicit id still reaches the booked one

    _, _, _ = run(env, [call("switch_plan", plan_id=str(old.id)), call("cancel_booking"), say("ok")], "cancel the earlier booking")
    # cancel_booking acted on the OLD plan (it has no live booking, so it says so) — not on the new one
    with session_scope() as s:
        assert s.get(Plan, new.id).status == "planning"


def test_switching_only_reaches_this_chats_plans_that_the_speaker_is_in(env):
    other_chat = str(sid("group-chat", "veg_friends"))
    run(env, [call("resolve_participants", people_text=""), say("ok")], "start", chat=other_chat)
    (foreign,) = plans_of(other_chat)
    (_, new) = plans_of()
    result, _, _ = run(env, [call("switch_plan", plan_id=str(foreign.id)), call("set_my_rsvp", status="accepted"), say("ok")], "x")
    assert result["plan_id"] == str(new.id)                                    # the switch to another chat's plan was refused
    with session_scope() as s:
        assert s.scalar(select(PlanParticipant.response_status).where(
            PlanParticipant.plan_id == new.id, PlanParticipant.user_id == uuid.UUID(ALBERTO))) == "accepted"   # the RSVP went to THIS chat's plan
        assert plan_store.current_plan(s, CHAT, str(foreign.id)) is None        # an explicit id from another chat is never used
        assert plan_store.current_plan(s, CHAT, str(uuid.uuid4())) is None


def test_the_plan_block_shows_the_group_what_it_may_see_and_nothing_private(env):
    (_, plan) = plans_of()
    with session_scope() as s:
        s.get(UserPreferences, uuid.UUID(BESTE)).cuisines_dislike = ["Zzzprivatedislike"]
        part = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uuid.UUID(BESTE)))
        s.add(PlanSuggestion(plan_id=plan.id, participant_id=part.id, kind="other", note="bring a cake"))
        option = s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id))
        s.add(Booking(plan_id=plan.id, option_id=option.id, booked_by=uuid.UUID(ALBERTO), provider="mock", status="confirmed",
                      start_at=plan.created_at, party_size=2, booking_phone_e164="+13125550101", confirmation_number="SA-TEST",
                      idempotency_key=str(uuid.uuid4())))
    block = plan_context.build(CHAT, str(plan.id), ALBERTO)
    assert "Beste: pending" in block and "Booking: confirmed at Beta for 2" in block and "SA-TEST" in block
    assert "Beste: bring a cake" in block                                       # open suggestions are group-visible
    assert "Zzzprivatedislike" not in block and "+1312" not in block            # no preferences, no phone numbers
    outsider = plan_context.build(CHAT, str(plan.id), str(sid("user", "diego")))
    assert "NOT in this plan" in outsider


def test_a_confirmation_stays_with_the_plan_that_was_being_discussed(env):
    """Switch to the booked plan; the next message ("yes, cancel it") must still be about that plan."""
    old, new = plans_of()
    with session_scope() as s:
        assert str(plan_store.current_plan(s, CHAT).id) == str(new.id)           # the default is the open plan…
    result, _, _ = run(env, [call("switch_plan", plan_id=str(old.id)), say("It's free to cancel. Sure?")], "cancel the first booking")
    assert result["plan_id"] == str(old.id)

    from app.persistence.messages import save_message
    save_message(CHAT, ALBERTO, "It's free to cancel. Sure?", sender_type="agent", plan_id=result["plan_id"])   # what the app saves after a run
    result2, model2, _ = run(env, [say("Done")], "yes, cancel it")
    assert result2["plan_id"] == str(old.id)                                      # …but the follow-up stays with the plan being discussed
    shown = [m.content for m in model2.seen[0] if not isinstance(m, SystemMessage)]
    assert "It's free to cancel. Sure?" in shown                                  # and it sees the question it just asked (carried over)
    block = model2.seen[0][0].content.split("# This plan")[1]                      # the plan block, not tools.md
    assert str(old.id) in block.split("\n\nOther plans in this chat")[0]

    with session_scope() as s:
        s.get(Plan, old.id).status = "cancelled"                                  # once it is closed the focus lapses
    result3, _, _ = run(env, [say("ok")], "what now?")
    assert result3["plan_id"] == str(new.id)


def test_other_members_activity_does_not_move_the_focus(env):
    """Only the agent's own replies set the focus. A system line (a vote, an RSVP) about a newer plan does not."""
    from app.persistence.messages import save_message
    (current,) = [p for p in plans_of() if p.status == "planning"]
    with session_scope() as s:
        newer = Plan(organizer_id=uuid.UUID(ALBERTO), thread_id=CHAT, status="planning")         # a second open plan, created later
        s.add(newer)
        s.flush()
        newer_id = str(newer.id)
    save_message(CHAT, ALBERTO, "agent talked about the first plan", sender_type="agent", plan_id=str(current.id))
    save_message(CHAT, ALBERTO, "Beste voted on the newer plan", sender_type="system", plan_id=newer_id)
    assert plan_store.run_default_plan_id(CHAT, ALBERTO) == str(current.id)                       # not the newer plan
    save_message(CHAT, ALBERTO, "now the agent talked about the newer one", sender_type="agent", plan_id=newer_id)
    assert plan_store.run_default_plan_id(CHAT, ALBERTO) == newer_id                              # the agent's own reply moves it


def test_the_real_runner_never_lets_a_run_approve_its_own_action(env):
    """End to end: the first call only proposes, an unclear reply changes nothing, and the person's own clear yes in
    their NEXT message carries out exactly what they were shown, whatever details the model passes then."""
    when = dict(date="2026-12-18", time_of_day="1pm")
    plan_id = plan_store.current_plan_id(CHAT)

    def start_at():
        with session_scope() as s:
            return s.get(Plan, uuid.UUID(plan_id)).start_at

    first = datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc)
    with session_scope() as s:
        s.get(Plan, uuid.UUID(plan_id)).start_at = first                   # a plan with a time: moving it needs a yes
    run(env, [call("set_plan_time", **when), say("Shall I move it to Dec 18 at 1 PM?")], "move it to Dec 18 at 1pm")
    assert start_at() == first                                               # first call: proposed, not done

    run(env, [call("set_plan_time", **when), say("Not yet, I need a clear yes")], "hmm, what about everyone else?")
    assert start_at() == first                                               # an unclear reply is not consent

    run(env, [call("set_plan_time", **{**when, "time_of_day": "3pm"}), say("Moved")], "yes")
    assert start_at() != first and start_at().hour in (19, 20)           # 1 PM Chicago: what they said yes to, not
                                                                             # the 3 PM the model passed after the yes
