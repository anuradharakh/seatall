"""Short-term memory: LangGraph's PostgresSaver (docs/MEMORY.md §2).

Each conversation's agent state is saved after every step, keyed by thread_id, so a
restart (or another Cloud Run instance) picks up the same conversation. Tables live
in the `langgraph` schema of the same database (DATABASE_URL). They are created by
`make migrate` (scripts/setup_langgraph.py), never at app start.
"""

import os
from functools import lru_cache

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.db.session import get_database_url

SCHEMA = "langgraph"
# Settings PostgresSaver requires; search_path keeps its tables out of `public`.
_CONN_KWARGS = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row,
                "options": f"-c search_path={SCHEMA}"}


def _conninfo(url: str | None) -> str:
    """psycopg wants a plain postgresql:// URL, not SQLAlchemy's +psycopg form."""
    return (url or get_database_url()).replace("postgresql+psycopg://", "postgresql://", 1)


def make_checkpointer(url: str | None = None) -> PostgresSaver:
    pool = ConnectionPool(_conninfo(url), min_size=1, open=True, kwargs=_CONN_KWARGS,
                          max_size=int(os.getenv("SEATALL_CHECKPOINT_POOL_SIZE", "5")))
    return PostgresSaver(pool)


@lru_cache(maxsize=1)
def get_checkpointer() -> PostgresSaver:
    """The process-wide saver, shared by the ReAct agent and the fallback pipeline (one pool)."""
    return make_checkpointer()


def setup_tables(url: str | None = None) -> None:
    """Create the schema and LangGraph's tables. Idempotent (LangGraph tracks its migrations)."""
    with psycopg.connect(_conninfo(url), **_CONN_KWARGS) as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        PostgresSaver(conn).setup()
