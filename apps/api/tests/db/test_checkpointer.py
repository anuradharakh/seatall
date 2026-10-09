"""S6 gate: short-term memory survives a restart and stays per thread (no LLM needed).

Run with local Postgres up:  make test-db
"""

import operator
import uuid
from typing import Annotated, TypedDict

import psycopg
import pytest
from langgraph.graph import END, START, StateGraph

from app.persistence.checkpoint import SCHEMA, _conninfo, make_checkpointer, setup_tables


class State(TypedDict):
    turns: Annotated[list[str], operator.add]


def _graph(saver):
    g = StateGraph(State)
    g.add_node("agent", lambda s: {"turns": ["agent"]})
    g.add_edge(START, "agent")
    g.add_edge("agent", END)
    return g.compile(checkpointer=saver)


@pytest.fixture(scope="module")
def url(test_db_url):
    setup_tables(test_db_url)
    setup_tables(test_db_url)  # idempotent
    yield test_db_url
    with psycopg.connect(_conninfo(test_db_url), autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


def test_tables_live_in_langgraph_schema(url):
    with psycopg.connect(_conninfo(url)) as conn:
        schemas = {r[0] for r in conn.execute(
            "SELECT table_schema FROM information_schema.tables WHERE table_name = 'checkpoints'")}
    assert schemas == {SCHEMA}


def test_conversation_survives_restart_and_threads_are_isolated(url):
    a = {"configurable": {"thread_id": str(uuid.uuid4())}}
    b = {"configurable": {"thread_id": str(uuid.uuid4())}}

    first = make_checkpointer(url)
    assert _graph(first).invoke({"turns": ["hi"]}, a)["turns"] == ["hi", "agent"]
    first.conn.close()                                   # "restart": new pool, new saver

    second = make_checkpointer(url)
    app = _graph(second)
    assert app.get_state(a).values["turns"] == ["hi", "agent"]
    assert app.invoke({"turns": ["again"]}, a)["turns"] == ["hi", "agent", "again", "agent"]
    assert app.get_state(b).values == {}                 # another conversation sees nothing
    second.conn.close()
