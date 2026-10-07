from __future__ import annotations

from pathlib import Path

import pytest

from seatall_mcp.db.database import Database
from seatall_mcp.repositories.group_repository import GroupRepository
from seatall_mcp.repositories.plan_repository import PlanRepository
from seatall_mcp.repositories.user_repository import UserRepository
from seatall_mcp.services.availability_service import AvailabilityService
from seatall_mcp.services.group_service import GroupService
from seatall_mcp.services.identity_service import IdentityService
from seatall_mcp.services.plan_service import PlanService


@pytest.fixture()
def services(tmp_path: Path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    users = UserRepository(database)
    groups = GroupRepository(database, users)
    plans = PlanRepository(database, users)
    return {
        "database": database,
        "users": users,
        "groups": groups,
        "plans": plans,
        "identity": IdentityService(users),
        "group_service": GroupService(groups),
        "availability": AvailabilityService(),
        "plan_service": PlanService(plans, groups, AvailabilityService()),
    }
