from __future__ import annotations

from typing import Any, Literal

from mcp.server import MCPServer

from seatall_mcp.auth.context import get_current_identity
from seatall_mcp.container import get_container
from seatall_mcp.models.schemas import AvailabilitySlotInput, GroupCreateInput, PlanCreateInput
from seatall_mcp.tools.helpers import with_current_user


def register_tools(mcp: MCPServer) -> None:
    @mcp.tool()
    def who_am_i() -> dict[str, Any]:
        """Return the SeatAll account associated with the authenticated MCP connection."""

        def action(user: dict) -> dict:
            identity = get_current_identity()
            return {
                "user_id": user["user_id"],
                "email": user["email"],
                "display_name": user["display_name"],
                "member_type": user.get("member_type"),
                "email_verified": user.get("email_verified", False),
                "preferences": user.get("preferences", {}),
                "calendar": user.get("calendar", {}),
                "auth_subject": identity.subject,
                "groups": get_container().group_service.list_my_groups(user),
            }

        return with_current_user(action)

    @mcp.tool()
    def create_my_group(name: str, member_emails: list[str]) -> dict[str, Any]:
        """Create a SeatAll group owned by the logged-in user.

        Email addresses identify invited members. The logged-in user's email is inferred from
        the OAuth token and must not be passed as an argument.
        """
        validated = GroupCreateInput(name=name, member_emails=member_emails)
        return with_current_user(
            lambda user: get_container().group_service.create_group(
                user,
                validated.name,
                [str(email) for email in validated.member_emails],
            )
        )

    @mcp.tool()
    def list_my_groups() -> dict[str, Any]:
        """List groups belonging to the logged-in SeatAll user."""
        return with_current_user(lambda user: get_container().group_service.list_my_groups(user))

    @mcp.tool()
    def create_group_plan(
        title: str,
        group_id: str | None = None,
        participant_emails: list[str] | None = None,
        activity_type: Literal["restaurant", "event", "restaurant_event"] = "restaurant",
        location: str = "Chicago, IL",
        start_at: str | None = None,
        end_at: str | None = None,
        budget_per_person: float | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Create a plan as the logged-in user using a saved group or participant emails.

        The organizer is always the authenticated user. Date-times must be ISO 8601 values with
        timezone offsets. Use the returned plan_id for later availability, option and voting tools.
        """
        validated = PlanCreateInput(
            title=title,
            group_id=group_id,
            participant_emails=participant_emails or [],
            activity_type=activity_type,
            location=location,
            start_at=start_at,
            end_at=end_at,
            budget_per_person=budget_per_person,
            notes=notes,
        )
        return with_current_user(
            lambda user: get_container().plan_service.create_plan(
                user, **validated.model_dump()
            )
        )

    @mcp.tool()
    def list_my_plans() -> dict[str, Any]:
        """List plans where the logged-in user is an organizer or participant."""
        return with_current_user(
            lambda user: get_container().plans.list_for_user(user["user_id"])
        )

    @mcp.tool()
    def get_group_plan(plan_id: str) -> dict[str, Any]:
        """Get a plan only when the logged-in user is one of its participants."""
        return with_current_user(
            lambda user: get_container().plans.get_for_user(plan_id, user["user_id"])
        )

    @mcp.tool()
    def submit_my_availability(
        plan_id: str,
        available_slots: list[dict[str, str]],
        response_status: Literal["accepted", "maybe", "declined"] = "accepted",
    ) -> dict[str, Any]:
        """Save availability for the logged-in participant and calculate common time windows.

        Each slot needs `start` and `end` ISO 8601 values with timezone offsets. A participant
        can only update their own availability; no user_id or email argument is accepted.
        """
        slots = [AvailabilitySlotInput.model_validate(item) for item in available_slots]
        return with_current_user(
            lambda user: get_container().plan_service.submit_availability(
                user, plan_id, response_status, slots
            )
        )

    @mcp.tool()
    def update_my_plan_preferences(plan_id: str, preferences: dict[str, Any]) -> dict[str, Any]:
        """Save the logged-in participant's plan-specific dining or event preferences."""
        return with_current_user(
            lambda user: get_container().plans.upsert_preferences(
                plan_id, user["user_id"], preferences
            )
        )

    @mcp.tool()
    def add_plan_option(
        plan_id: str,
        title: str,
        option_type: Literal["restaurant", "event", "restaurant_event"] = "restaurant",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Add a restaurant, event or combined itinerary option to a plan."""
        return with_current_user(
            lambda user: get_container().plans.add_option(
                plan_id, user["user_id"], title, option_type, details or {}
            )
        )

    @mcp.tool()
    def vote_on_plan_option(
        plan_id: str,
        option_id: str,
        vote: Literal["preferred", "acceptable", "no"],
        comment: str | None = None,
    ) -> dict[str, Any]:
        """Record or replace the logged-in participant's vote for one plan option."""
        return with_current_user(
            lambda user: get_container().plans.record_vote(
                plan_id, option_id, user["user_id"], vote, comment
            )
        )

    @mcp.tool()
    def get_plan_vote_results(plan_id: str) -> dict[str, Any]:
        """Return ranked voting results for a plan the logged-in user belongs to."""
        return with_current_user(
            lambda user: get_container().plans.vote_results(plan_id, user["user_id"])
        )

    @mcp.tool()
    def finalize_group_plan(plan_id: str, option_id: str) -> dict[str, Any]:
        """Finalize the selected option. Only the authenticated plan organizer may do this."""
        return with_current_user(
            lambda user: get_container().plans.finalize(plan_id, user["user_id"], option_id)
        )
