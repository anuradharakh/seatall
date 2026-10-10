"""The fallback pipeline (SEATALL_USE_AGENT=false) keeps its memory in Postgres, not in Python dicts.

A tiny real LangGraph (same state shape, real Postgres checkpointer) stands in for the nodes so no
LLM is needed; what is tested is the plumbing around them.
Run with local Postgres up:  make test-db
"""

import json
import uuid

import pytest
from langgraph.graph import END, StateGraph
from sqlalchemy import select

from app.agents import legacy_runner
from app.agents.state import ChatState
from app.db.models import Message, Plan, PlanOption, PlanParticipant
from app.db.session import session_scope
from app.persistence.checkpoint import SCHEMA, make_checkpointer, setup_tables
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = "legacy-chat-1"
PLACES = [{"place_id": "lg-1", "name": "Alpha", "address": "1 A St", "group_match_score": 91, "match_reasons": ["nice"]}]


def fake_node(state):
    """Behaves like the real nodes where it matters: reads memory, sets the 'asked' flag, returns venues."""
    seen = {"history": len(state.get("history") or []), "asked": state.get("asked_participants"),
            "last_places": len(state.get("last_places") or []), "message": state["message"],
            "recent": [h["text"] for h in (state.get("history") or [])][-2:]}
    return {"reply": json.dumps(seen), "asked_participants": True, "intent": "restaurant", "places": PLACES,
            "group_info": {"resolved": True, "preferences": {"members": [{"user_id": BESTE}]}}}


def build(saver):
    g = StateGraph(ChatState)
    g.add_node("only", fake_node)
    g.set_entry_point("only")
    g.add_edge("only", END)
    return g.compile(checkpointer=saver)


@pytest.fixture(scope="module")
def graph(seeded, test_db_url):
    setup_tables(test_db_url)
    saver = make_checkpointer(test_db_url)
    mp = pytest.MonkeyPatch()
    mp.setattr(legacy_runner, "chat_graph", build(saver))
    yield {"saver": saver, "mp": mp}
    mp.undo()
    import psycopg
    from app.persistence.checkpoint import _conninfo
    with psycopg.connect(_conninfo(test_db_url), autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


def turn(message):
    return legacy_runner.run(CHAT, ALBERTO, message, "America/Chicago")


def test_first_turn_gets_defaults_and_saves_both_sides_of_the_conversation(graph):
    out = turn("find us dinner")
    seen = json.loads(out["reply"])
    assert (seen["history"], seen["asked"], seen["last_places"], seen["message"]) == (0, False, 0, "find us dinner")
    with session_scope() as s:
        texts = [(m.sender_type, m.text[:20]) for m in s.scalars(select(Message).where(Message.sender_type.in_(("user", "agent"))).order_by(Message.id))
                 if "find us dinner" in (m.text or "") or '"history"' in (m.text or "")]
    assert [t[0] for t in texts] == ["user", "agent"]


def test_the_second_turn_remembers_flags_venues_and_history_from_postgres(graph):
    out = turn("what about the second one?")
    seen = json.loads(out["reply"])
    assert seen["asked"] is True                                    # carried by the checkpointer, not passed in
    assert seen["last_places"] == 1                                 # the venues shown last turn
    assert seen["history"] == 2                                     # the user and the agent message, from the messages table


def test_memory_survives_a_restart(graph, test_db_url):
    graph["saver"].conn.close()                                     # "restart": the old pool is gone; a new pool, a new compiled graph
    graph["mp"].setattr(legacy_runner, "chat_graph", build(make_checkpointer(test_db_url)))
    seen = json.loads(turn("and after the restart?")["reply"])
    assert seen["asked"] is True and seen["last_places"] == 1 and seen["history"] == 4


def test_another_chat_remembers_nothing(graph):
    seen = json.loads(legacy_runner.run("legacy-chat-2", ALBERTO, "hello", None)["reply"])
    assert (seen["asked"], seen["last_places"], seen["history"]) == (False, 0, 0)


def test_the_turn_is_recorded_on_the_plan_so_voting_and_contacts_work(graph):
    out = turn("one more")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        who = {str(u) for u in s.scalars(select(PlanParticipant.user_id).where(PlanParticipant.plan_id == plan.id))}
        opts = s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id)).all()
    assert who == {ALBERTO, BESTE} and [o.name for o in opts] == ["Alpha"]
    assert out["places"][0]["option_id"] == str(opts[0].id)         # the web app can vote on it


def test_streaming_yields_steps_then_a_result_with_option_ids(graph):
    events = [json.loads(chunk[len("data: "):]) for chunk in legacy_runner.stream("legacy-chat-3", ALBERTO, "stream me", None)]
    assert events[-1]["type"] == "result" and events[-1]["places"][0]["option_id"]
    assert not [e for e in events if e["type"] == "error"]


def test_private_chats_do_not_leak_into_each_other_but_a_group_chat_shares_what_members_wrote(graph):
    from app.chat import service
    # two private chats of the same user share one assistant conversation, yet stay separate
    legacy_runner.run("private-a", ALBERTO, "only in A", None)
    seen_b = json.loads(legacy_runner.run("private-b", ALBERTO, "only in B", None)["reply"])
    assert seen_b["history"] == 0 and "only in A" not in str(seen_b)

    group_chat = str(sid("group-chat", "dinner_duo"))
    service.post_message(BESTE, group_chat, "Beste says: I'm free Friday")       # written by someone else, through the conversation API
    seen = json.loads(legacy_runner.run(group_chat, ALBERTO, "plan it", None)["reply"])
    assert "Beste says: I'm free Friday" in seen["recent"]                        # the group chat's history comes from `messages`
