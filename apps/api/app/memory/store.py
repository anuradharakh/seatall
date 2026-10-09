"""Long-term notes and facts: LangGraph's PostgresStore with a pgvector index (MEMORY.md §4.3).

  ("user",  <user_id>,  "notes")   what someone tends to like; visible only to them
  ("group", <group_id>, "facts")   what a group tends to do

Same database as everything else, in the `langgraph` schema next to the checkpoints.
Embeddings come from Vertex AI; tests pass their own `embed` so no network is needed.
"""

import os
from functools import lru_cache

import psycopg
from langgraph.store.postgres import PostgresStore
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.persistence.checkpoint import SCHEMA, _conninfo

DIMS = 768                                             # text-embedding-005
EMBEDDING_MODEL = os.getenv("SEATALL_EMBEDDING_MODEL", "text-embedding-005")
# `public` stays on the path so the `vector` type (installed there) resolves.
_KWARGS = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row,
           "options": f"-c search_path={SCHEMA},public"}


def vertex_embeddings():
    from langchain_google_vertexai import VertexAIEmbeddings
    return VertexAIEmbeddings(model_name=EMBEDDING_MODEL, project=os.getenv("GCP_PROJECT_ID"),
                              location=os.getenv("GCP_LOCATION", "us-central1"))


def _index(embed=None) -> dict:
    return {"dims": DIMS, "embed": embed or vertex_embeddings(), "fields": ["text"]}


def make_store(url: str | None = None, embed=None) -> PostgresStore:
    pool = ConnectionPool(_conninfo(url), min_size=1, open=True, kwargs=_KWARGS,
                          max_size=int(os.getenv("SEATALL_STORE_POOL_SIZE", "5")))
    return PostgresStore(pool, index=_index(embed))


@lru_cache(maxsize=1)
def get_store() -> PostgresStore:
    """The process-wide store (created on first use, so importing the app needs no Vertex access)."""
    return make_store()


def setup_store(url: str | None = None) -> None:
    """Create the store tables and the vector index. Idempotent; run by `make migrate`."""
    with psycopg.connect(_conninfo(url), **_KWARGS) as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        PostgresStore(conn, index=_index(embed=lambda texts: [[0.0] * DIMS for _ in texts])).setup()
