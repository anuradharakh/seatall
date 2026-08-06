from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from uuid import uuid4

from seatall_mcp.db.database import Database
from seatall_mcp.models.schemas import CurrentIdentity


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def public_user(row: sqlite3.Row | dict) -> dict:
    data = dict(row)
    preferences = json.loads(data.pop("preferences_json", "{}") or "{}")
    calendar = json.loads(data.pop("calendar_json", "{}") or "{}")
    data.pop("password_salt", None)
    data.pop("password_hash", None)
    data["email_verified"] = bool(data.get("email_verified"))
    data["preferences"] = preferences
    data["calendar"] = calendar
    return data


class UserRepository:
    def __init__(self, database: Database):
        self.database = database

    def upsert_authenticated_user(self, identity: CurrentIdentity) -> dict:
        email = str(identity.email).lower()
        with self.database.transaction() as connection:
            existing = connection.execute(
                "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)
            ).fetchone()
            if existing:
                connection.execute(
                    "UPDATE users SET auth_subject = ?, display_name = COALESCE(?, display_name), "
                    "email_verified = 1, updated_at = ? WHERE user_id = ?",
                    (identity.subject, identity.display_name, utc_now(), existing["user_id"]),
                )
                row = connection.execute(
                    "SELECT * FROM users WHERE user_id = ?", (existing["user_id"],)
                ).fetchone()
                return public_user(row)

            user_id = f"usr_{uuid4().hex[:12]}"
            now = utc_now()
            connection.execute(
                """
                INSERT INTO users(
                    user_id, email, display_name, member_type, email_verified,
                    preferences_json, calendar_json, auth_subject, created_at, updated_at
                ) VALUES (?, ?, ?, 'seatall_member', 1, '{}', '{}', ?, ?, ?)
                """,
                (user_id, email, identity.display_name, identity.subject, now, now),
            )
            row = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            return public_user(row)

    def get_or_create_by_email(self, email: str, connection: sqlite3.Connection) -> dict:
        normalized = email.lower().strip()
        row = connection.execute(
            "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (normalized,)
        ).fetchone()
        if row:
            return public_user(row)
        user_id = f"usr_{uuid4().hex[:12]}"
        display_name = normalized.split("@", 1)[0].replace(".", " ").title()
        now = utc_now()
        connection.execute(
            """
            INSERT INTO users(
                user_id, email, display_name, member_type, email_verified,
                preferences_json, calendar_json, created_at, updated_at
            ) VALUES (?, ?, ?, 'seatall_member', 0, '{}', '{}', ?, ?)
            """,
            (user_id, normalized, display_name, now, now),
        )
        row = connection.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return public_user(row)

    def get_by_id(self, user_id: str) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            return public_user(row) if row else None

    def list_demo_members(self) -> list[dict]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM users WHERE member_type = 'seatall_member' ORDER BY user_id"
            ).fetchall()
            return [public_user(row) for row in rows]
