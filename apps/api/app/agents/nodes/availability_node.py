# app/agents/nodes/availability_node.py
# WHAT CHANGED:
# Before:  just returned mock_busy_slots from the single user's profile
# Now:     if a group is active, returns per-member availability with
#          busy slots for all members and notes about disconnected calendars.
#          Falls back to single-user calendar if no group.

from app.agents.state import ChatState
from app.services.group_resolver import get_group_availability


def availability_node(state: ChatState):
    group_info = state.get("group_info", {})
    profile = state.get("user_profile", {})

    # If a group was resolved, get availability for ALL members
    if group_info.get("resolved"):
        availability = group_info.get("availability", {})
        return {"availability": availability}

    # Otherwise fall back to single user's calendar
    calendar = profile.get("calendar", {})
    return {
        "availability": {
            "per_member": {
                profile.get("name", "User"): {
                    "connected": calendar.get("connected", False),
                    "busy_slots": calendar.get("mock_busy_slots", []),
                }
            },
            "all_busy_slots": calendar.get("mock_busy_slots", []),
            "not_connected": [] if calendar.get("connected") else [profile.get("name", "User")],
            "note": (
                "Calendar connected." if calendar.get("connected")
                else f"{profile.get('name', 'User')} has not connected a calendar."
            ),
        }
    }