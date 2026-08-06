from __future__ import annotations

from functools import lru_cache

from seatall_mcp.auth.demo_oauth import DemoOAuthService
from seatall_mcp.config import get_settings
from seatall_mcp.db.database import Database
from seatall_mcp.db.seed_data import seed_demo_data
from seatall_mcp.repositories.group_repository import GroupRepository
from seatall_mcp.repositories.plan_repository import PlanRepository
from seatall_mcp.repositories.user_repository import UserRepository
from seatall_mcp.services.availability_service import AvailabilityService
from seatall_mcp.services.group_service import GroupService
from seatall_mcp.services.identity_service import IdentityService
from seatall_mcp.services.plan_service import PlanService


class ServiceContainer:
    def __init__(self):
        settings = get_settings()
        self.database = Database(settings.database_path)
        self.database.initialize()
        seed_demo_data(self.database, settings)

        self.users = UserRepository(self.database)
        self.groups = GroupRepository(self.database, self.users)
        self.plans = PlanRepository(self.database, self.users)
        self.demo_oauth = DemoOAuthService(self.database, settings)

        self.identity_service = IdentityService(self.users)
        self.group_service = GroupService(self.groups)
        self.availability_service = AvailabilityService()
        self.plan_service = PlanService(self.plans, self.groups, self.availability_service)


@lru_cache(maxsize=1)
def get_container() -> ServiceContainer:
    return ServiceContainer()
