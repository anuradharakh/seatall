from __future__ import annotations

from seatall_mcp.models.schemas import CurrentIdentity
from seatall_mcp.repositories.user_repository import UserRepository


class IdentityService:
    def __init__(self, users: UserRepository):
        self.users = users

    def ensure_user(self, identity: CurrentIdentity) -> dict:
        return self.users.upsert_authenticated_user(identity)
