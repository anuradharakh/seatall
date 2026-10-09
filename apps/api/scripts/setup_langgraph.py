"""Create LangGraph's tables in the `langgraph` schema of DATABASE_URL — run by `make migrate`.

Safe to run repeatedly. Kept out of app start-up so Cloud Run instances never race to create tables.
"""

from app.persistence.checkpoint import SCHEMA, setup_tables

if __name__ == "__main__":
    setup_tables()
    print(f"LangGraph tables ready in schema '{SCHEMA}'")
