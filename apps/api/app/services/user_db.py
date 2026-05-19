# app/services/user_db.py
# User profile lookups and preference defaults builder.
# Works with MOCK_USERS and MOCK_GROUPS from data/mock_users.py.
# In production, replace with real database queries.

from app.data.mock_users import MOCK_USERS, MOCK_GROUPS
from typing import Optional


def get_user_profile(user_id: str) -> dict | None:
    """Return a user's full profile dict, or None if not found."""
    return MOCK_USERS.get(user_id)


def get_user_groups_list(user_id: str) -> list[dict]:
    """Return all groups the user belongs to."""
    result = []
    for g in MOCK_GROUPS.values():
        if user_id in g["member_ids"]:
            result.append({
                "group_id": g["group_id"],
                "name": g["name"],
                "member_ids": g["member_ids"],
                "member_count": len(g["member_ids"]),
            })
    return result


def build_profile_defaults(user_id: str) -> dict:
    """
    Build a defaults dict from the user profile.
    Used by the intent parser as fallback values when the user
    doesn't specify something in the conversation.
    """
    profile = get_user_profile(user_id)
    if not profile:
        return {}

    prefs = profile.get("preferences", {})
    cuisines = prefs.get("cuisines", [])
    vibes = prefs.get("vibe", [])
    dietary = prefs.get("dietary", [])
    budget = prefs.get("budget_per_person")

    special_requests = ", ".join(dietary) if dietary else None

    return {
        "user_id": user_id,
        "location_area": "Chicago",
        "venue_preferences": {
            "cuisine": cuisines[0] if cuisines else None,
            "atmosphere": vibes[0] if vibes else None,
            "budget_min": budget,
            "budget_max": budget,
        },
        "special_requests": special_requests,
    }
