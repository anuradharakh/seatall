# app/persistence/tokens.py
# Persist connected Google Calendar OAuth tokens in SQLite so a connection SURVIVES
# a server restart. They used to live in an in-memory dict (state.memory), which is
# wiped every time the process restarts — and with --reload that's every code edit,
# which is why you had to reconnect constantly. Local file seatall.db; moves to the
# encrypted calendar_connections table in Postgres in S16.

import json
import os
import sqlite3

_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "seatall.db"
)

_conn = sqlite3.connect(_DB_PATH, check_same_thread=False)
_conn.execute(
    "CREATE TABLE IF NOT EXISTS calendar_tokens ("
    " user_id TEXT PRIMARY KEY,"
    " token_json TEXT NOT NULL"
    ")"
)
_conn.commit()


def save_token(user_id: str, token: dict) -> None:
    """Insert or replace the stored token for a user."""
    _conn.execute(
        "INSERT INTO calendar_tokens (user_id, token_json) VALUES (?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET token_json = excluded.token_json",
        (user_id, json.dumps(token)),
    )
    _conn.commit()


def get_token(user_id: str) -> dict | None:
    """The stored token for a user, or None if they haven't connected."""
    row = _conn.execute(
        "SELECT token_json FROM calendar_tokens WHERE user_id = ?", (user_id,)
    ).fetchone()
    return json.loads(row[0]) if row else None


def delete_token(user_id: str) -> None:
    """Forget a user's connection (disconnect)."""
    _conn.execute("DELETE FROM calendar_tokens WHERE user_id = ?", (user_id,))
    _conn.commit()
