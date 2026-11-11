"""A separate outing in a chat that already has an open plan gets its own plan (start_new_plan, 2026-11-09).

Found in the app: in SeatAll Team's chat, with "Bowling for Minhae's birthday" open, Beste asked for "a separate brunch
outing" three times; the brunch places were saved into the bowling plan, next to its old options and votes, and
routing saved the brunch's outing type over the bowling plan's. The real agent, tools and Postgres run here; only
the model is scripted. No LLM.

Run with local Postgres up:  make test-db
"""

import uuid

from langchain_core.messages import SystemMessage, ToolMessage
from sqlalchemy import select

from app.agents import decisions, routing
from app.db.models import ActivityEvent, Plan, PlanOption
from app.db.session import session_scope
from app.persistence.messages import save_message
from app.registry import outings
from scripts.seed import sid
from tests.db.test_plan_memory import ALPHA, BETA, call, env, options_of, plans_of, run, say  # noqa: F401

BESTE = str(sid("user", "beste"))
CHAT = str(sid("group-chat", "new_friends"))
QUIET = str(sid("group-chat", "climbing_club"))


def tool_result(model, name):
    return [m.content for m in model.seen[-1] if isinstance(m, ToolMessage) and m.name == name]


def test_a_separate_outing_gets_its_own_plan_and_the_open_one_is_untouched(env):
    run(env, [call("resolve_participants", people_text=""), call("rank_venues", venues=[ALPHA]), say("Found Alpha")],
        "@SeatAll bowling for the birthday", chat=CHAT, user=BESTE)
    (old,) = plans_of(CHAT)
    with session_scope() as s:
        s.get(Plan, old.id).subcategory = "activity_venue"

    result, model, _ = run(env, [call("start_new_plan", title="Sunday brunch"), call("resolve_participants", people_text=""),
                                 call("rank_venues", venues=[BETA]), say("Found Beta")],
                           "a separate brunch outing, not the birthday", chat=CHAT, user=BESTE)
    old_now, new = plans_of(CHAT)
    assert old_now.id == old.id and result["plan_id"] == str(new.id)          # the turn ended on the new plan
    assert options_of(str(new.id)) == ["Beta"] and options_of(str(old.id)) == ["Alpha"]   # each plan keeps its own places
    assert new.title == "Sunday brunch" and str(new.organizer_id) == BESTE and new.status == "planning"
    assert new.group_id == old.group_id is not None                             # the same group chat's group
    assert old_now.status == "planning" and old_now.subcategory == "activity_venue"   # the old plan is as it was
    block = model.seen[-1][0].content.split("# This plan")[1]
    assert "Other plans in this chat" in block and str(old.id) in block.split("Other plans in this chat")[1]

    from tests.db.test_plan_memory import texts, thread
    agent = run(env, [say("x")], "noop", chat=CHAT, user=BESTE, plan_id=str(old.id))[2]
    assert not any("separate brunch" in t for t in texts(thread(agent, str(old.id))))   # the brunch turn left the old memory
    assert any("separate brunch" in t for t in texts(thread(agent, str(new.id))))       # …and is in the new plan's
    save_message(CHAT, BESTE, "Found Beta", sender_type="agent", plan_id=result["plan_id"])   # what the app saves after a run
    nxt, _, _ = run(env, [say("Sunday at 11?")], "what time?", chat=CHAT, user=BESTE)
    assert nxt["plan_id"] == str(new.id)                                      # the next message stays with the new plan


def test_back_to_the_old_plan_with_switch_plan(env):
    old, new = plans_of(CHAT)
    result, _, _ = run(env, [call("switch_plan", plan_id=str(old.id)), say("The birthday plan has Alpha.")],
                       "what about the birthday?", chat=CHAT, user=BESTE)
    assert result["plan_id"] == str(old.id)
    assert len(plans_of(CHAT)) == 2


def test_called_twice_in_one_turn_it_makes_one_plan(env):
    before = len(plans_of(CHAT))
    _, model, _ = run(env, [call("start_new_plan"), call("start_new_plan"), say("ok")], "another separate one", chat=CHAT, user=BESTE)
    assert len(plans_of(CHAT)) == before + 1
    assert "Already started in this turn" in tool_result(model, "start_new_plan")[-1]


def test_a_plans_own_chat_never_gets_a_second_plan(env):
    old = plans_of(CHAT)[0]
    before = len(plans_of(CHAT))
    _, model, _ = run(env, [call("start_new_plan"), say("ok")], "separate outing", chat=CHAT, user=BESTE, plan_id=str(old.id))
    assert len(plans_of(CHAT)) == before
    assert '"started": false' in tool_result(model, "start_new_plan")[-1]


def test_with_no_open_plan_it_just_plans_as_usual(env):
    _, model, _ = run(env, [call("start_new_plan"), say("Who's coming?")], "separate brunch", chat=QUIET, user=BESTE)
    assert plans_of(QUIET) == []
    assert "no open plan yet" in tool_result(model, "start_new_plan")[0]


def test_routing_hands_this_turns_outing_to_the_new_plan_and_gives_the_old_one_back_its_own(env):
    """Routing ran on the open plan before the agent: it saved "restaurant_meal" over the bowling plan, and carried
    the birthday from that plan's history. Both go: the bowling plan gets its outing back, the brunch plan gets the
    brunch, and the birthday stays with the birthday plan."""
    with session_scope() as s:
        old = Plan(organizer_id=uuid.UUID(BESTE), thread_id=QUIET, status="planning", subcategory="restaurant_meal")
        new = Plan(organizer_id=uuid.UUID(BESTE), thread_id=QUIET, status="planning")
        s.add_all([old, new])
        s.flush()
        old_id, new_id = str(old.id), str(new.id)
    rid = decisions.log_decision("routing", plan_id=old_id, conversation_id=QUIET, user_id=BESTE, input_summary="separate brunch",
                                 output={"label": "restaurant_meal", "occasion": "birthday", "where": "out"}, route="clear")
    facts = routing.RoutingFacts("clear", routing.RouteDecision("restaurant_meal", 0.9), outings.lookup("restaurant_meal"),
                                 outings.lookup("activity_venue"), occasion=outings.occasion("birthday"))
    note = {"facts": facts, "plan_id": old_id, "decision_id": rid, "replaced": ("activity_venue",), "own_occasion": None}

    moved, _ = routing.move_to_new_plan(note, old_id, new_id, QUIET, BESTE)
    assert moved
    with session_scope() as s:
        assert s.get(Plan, uuid.UUID(old_id)).subcategory == "activity_venue"     # given back
        assert s.get(Plan, uuid.UUID(new_id)).subcategory == "restaurant_meal"    # the brunch's
        row = s.get(ActivityEvent, rid)
        assert str(row.plan_id) == new_id and row.payload["plan_id"] == new_id
        assert row.payload["output"]["occasion"] is None and row.payload["output"]["moved_from_plan"] == old_id
    h = routing._history(new_id, QUIET)
    assert h.activity == "restaurant_meal" and h.occasion is None                  # the new plan's own history
    assert routing._history(old_id, QUIET).activity is None                         # nothing of the brunch left on the old one
    assert note["facts"].occasion is None
    assert routing.move_to_new_plan(note, old_id, new_id, QUIET, BESTE) == (False, None)   # once: the note is the new plan's now
    with session_scope() as s:
        for pid in (old_id, new_id):
            s.delete(s.get(Plan, uuid.UUID(pid)))


def test_an_occasion_the_message_itself_names_goes_with_the_new_plan(env):
    with session_scope() as s:
        old = Plan(organizer_id=uuid.UUID(BESTE), thread_id=QUIET, status="planning")
        new = Plan(organizer_id=uuid.UUID(BESTE), thread_id=QUIET, status="planning")
        s.add_all([old, new])
        s.flush()
        old_id, new_id = str(old.id), str(new.id)
    rid = decisions.log_decision("routing", plan_id=old_id, conversation_id=QUIET, user_id=BESTE, input_summary="a separate birthday brunch",
                                 output={"label": "restaurant_meal", "occasion": "birthday"}, route="clear")
    facts = routing.RoutingFacts("clear", routing.RouteDecision("restaurant_meal", 0.9, occasion="birthday", occasion_probability=0.95),
                                 outings.lookup("restaurant_meal"), None, occasion=outings.occasion("birthday"))
    note = {"facts": facts, "plan_id": old_id, "decision_id": rid, "replaced": None,
            "own_occasion": routing._own_occasion(facts.decision, facts)}
    assert note["own_occasion"] == "birthday"
    routing.move_to_new_plan(note, old_id, new_id, QUIET, BESTE)
    assert routing._history(new_id, QUIET).occasion == "birthday"
    with session_scope() as s:
        assert s.get(Plan, uuid.UUID(old_id)).subcategory is None                   # nothing was saved over it: nothing given back
        for pid in (old_id, new_id):
            s.delete(s.get(Plan, uuid.UUID(pid)))
