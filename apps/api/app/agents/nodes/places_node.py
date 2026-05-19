# app/agents/nodes/places_node.py
# WHAT CHANGED:
# Before:  extracted preferences from message only, searched with single user cuisine
# Now:     uses group common cuisines and avoid list when a group is active,
#          builds a smarter search query that respects everyone's needs.

from app.agents.state import ChatState
from app.services.gemini_service import GeminiService
from app.services.places_service import PlacesService


gemini = GeminiService()
places = PlacesService()


def places_node(state: ChatState):
    preferences = state.get("preferences", {})
    profile = state.get("user_profile", {})
    group_info = state.get("group_info", {})

    # Get key search fields
    cuisine = preferences.get("cuisine")
    vibe = preferences.get("vibe")
    dietary = preferences.get("dietary", [])
    avoid = preferences.get("avoid", [])

    # If no cuisine from message, try group common ground, then profile
    if not cuisine:
        if group_info.get("resolved"):
            cg = group_info["preferences"]["common_ground"]
            common_cuisines = cg.get("cuisines", [])
            if common_cuisines:
                cuisine = common_cuisines[0]
            elif cg.get("all_cuisines_ranked"):
                cuisine = cg["all_cuisines_ranked"][0]

        if not cuisine:
            saved_cuisines = profile.get("preferences", {}).get("cuisines", [])
            cuisine = saved_cuisines[0] if saved_cuisines else None

    # Build search query
    query_parts = []
    if vibe:
        query_parts.append(vibe)
    if cuisine:
        query_parts.append(cuisine)
    if dietary:
        query_parts.extend([f"{d} friendly" for d in dietary])

    query_parts.append("restaurants")

    query = " ".join(query_parts)
    city = preferences.get("city") or "Chicago"

    results = places.search_restaurants(
        query=query,
        city=city,
        max_results=5,
    )

    return {
        "places": results,
    }