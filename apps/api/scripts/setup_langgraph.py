"""Create LangGraph's tables in the `langgraph` schema of DATABASE_URL — run by `make migrate`.

Safe to run repeatedly. Kept out of app start-up so Cloud Run instances never race to create tables.
"""

from app.memory.store import setup_store
from app.persistence.checkpoint import SCHEMA, setup_tables

if __name__ == "__main__":
    setup_tables()
    setup_store()
    print(f"LangGraph tables ready in schema '{SCHEMA}' (checkpoints + notes store with vector index)")
