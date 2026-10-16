from __future__ import annotations

from seatall_mcp.repositories.group_repository import GroupRepository


class GroupService:
    def __init__(self, groups: GroupRepository):
        self.groups = groups

    def create_group(self, current_user: dict, name: str, member_emails: list[str]) -> dict:
        owner_email = current_user["email"].lower()
        cleaned = [email.lower().strip() for email in member_emails if email.lower().strip() != owner_email]
        return self.groups.create(current_user["user_id"], name, cleaned)

    def list_my_groups(self, current_user: dict) -> list[dict]:
        return self.groups.list_for_user(current_user["user_id"])
