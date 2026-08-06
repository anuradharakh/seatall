from __future__ import annotations

from seatall_mcp.models.schemas import AvailabilitySlotInput
from seatall_mcp.repositories.group_repository import GroupRepository
from seatall_mcp.repositories.plan_repository import PlanRepository
from seatall_mcp.services.availability_service import AvailabilityService


class PlanService:
    def __init__(
        self,
        plans: PlanRepository,
        groups: GroupRepository,
        availability: AvailabilityService,
    ):
        self.plans = plans
        self.groups = groups
        self.availability = availability

    def create_plan(self, current_user: dict, **data) -> dict:
        group_id = data.get("group_id")
        if group_id:
            self.groups.get_for_user(group_id, current_user["user_id"])
        participant_emails = [str(item).lower() for item in data.get("participant_emails", [])]
        return self.plans.create(
            organizer_user_id=current_user["user_id"],
            title=data["title"],
            group_id=group_id,
            participant_emails=participant_emails,
            activity_type=data["activity_type"],
            location=data["location"],
            start_at=data["start_at"].isoformat() if data.get("start_at") else None,
            end_at=data["end_at"].isoformat() if data.get("end_at") else None,
            budget_per_person=data.get("budget_per_person"),
            notes=data.get("notes"),
        )

    def submit_availability(
        self,
        current_user: dict,
        plan_id: str,
        response_status: str,
        slots: list[AvailabilitySlotInput],
    ) -> dict:
        plan = self.plans.replace_availability(
            plan_id,
            current_user["user_id"],
            response_status,
            [(slot.start.isoformat(), slot.end.isoformat()) for slot in slots],
        )
        return {"plan": plan, "common_slots": self.availability.common_slots(plan)}
