# app/agents/nodes/profile_node.py
# WHAT CHANGED:
# Before:  just did MOCK_USERS.get(user_id)
# Now:     loads profile + checks if the message mentions a group
#          if group found → aggregates preferences and stores in state

from app.agents.state import ChatState
from app.services.user_db import get_user_profile
from app.services.group_resolver import (
    resolve_group_name,
    aggregate_group_preferences,
    get_group_availability,
    format_group_summary,
)


def profile_node(state: ChatState):
    user_id = state["user_id"]
    message = state["message"]

    # 1. Load user profile
    profile = get_user_profile(user_id) or {}

    # 2. Try to resolve a group from the message
    group = resolve_group_name(user_id, message)
    group_info = {}

    if group:
        prefs = aggregate_group_preferences(group["member_ids"])
        availability = get_group_availability(group["member_ids"])
        summary = format_group_summary(group, prefs, availability)

        group_info = {
            "resolved": True,
            "group_id": group["group_id"],
            "group_name": group["name"],
            "member_ids": group["member_ids"],
            "member_count": len(group["member_ids"]),
            "preferences": prefs,
            "availability": availability,
            "summary": summary,
        }
    else:
        group_info = {"resolved": False}

    return {
        "user_profile": profile,
        "group_info": group_info,
    }