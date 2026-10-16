from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from seatall_mcp.db.database import Database
from seatall_mcp.repositories.user_repository import UserRepository


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class GroupRepository:
    def __init__(self, database: Database, users: UserRepository):
        self.database = database
        self.users = users

    def create(self, owner_user_id: str, name: str, member_emails: list[str]) -> dict:
        group_id = f"grp_{uuid4().hex[:12]}"
        now = utc_now()
        unique_emails = list(dict.fromkeys(email.lower().strip() for email in member_emails))
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO groups(group_id, name, owner_user_id, created_at) VALUES (?, ?, ?, ?)",
                (group_id, name.strip(), owner_user_id, now),
            )
            connection.execute(
                "INSERT INTO group_members(group_id, user_id, role, joined_at) VALUES (?, ?, 'owner', ?)",
                (group_id, owner_user_id, now),
            )
            for email in unique_emails:
                member = self.users.get_or_create_by_email(email, connection)
                connection.execute(
                    "INSERT OR IGNORE INTO group_members(group_id, user_id, role, joined_at) "
                    "VALUES (?, ?, 'member', ?)",
                    (group_id, member["user_id"], now),
                )
        return self.get_for_user(group_id, owner_user_id)

    def list_for_user(self, user_id: str) -> list[dict]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT g.* FROM groups g "
                "JOIN group_members gm ON gm.group_id = g.group_id "
                "WHERE gm.user_id = ? ORDER BY g.created_at DESC",
                (user_id,),
            ).fetchall()
            return [self._with_members(connection, dict(row)) for row in rows]

    def get_for_user(self, group_id: str, user_id: str) -> dict:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT g.* FROM groups g JOIN group_members gm ON gm.group_id = g.group_id "
                "WHERE g.group_id = ? AND gm.user_id = ?",
                (group_id, user_id),
            ).fetchone()
            if not row:
                raise PermissionError("Group was not found or the current user is not a member")
            return self._with_members(connection, dict(row))

    def _with_members(self, connection, group: dict) -> dict:
        members = connection.execute(
            "SELECT u.user_id, u.email, u.display_name, gm.role FROM group_members gm "
            "JOIN users u ON u.user_id = gm.user_id WHERE gm.group_id = ? ORDER BY gm.joined_at",
            (group["group_id"],),
        ).fetchall()
        group["members"] = [dict(row) for row in members]
        group["member_count"] = len(members)
        return group
