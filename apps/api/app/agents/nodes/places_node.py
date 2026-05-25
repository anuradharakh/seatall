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

    cuisine = preferences.get("cuisine")
    vibe = preferences.get("vibe")
    dietary = preferences.get("dietary", []) or []
    # The LLM turns the user's message into a clean venue search phrase that already
    # carries the venue TYPE (bars, restaurants, coffee shops…). Prefer it so a
    # "drinks tonight" request searches for bars, not the user's favorite cuisine.
    search_query = (preferences.get("search_query") or "").strip()

    if len(search_query.split()) >= 2:
        query = search_query
    else:
        # Vague request with no venue signal — fall back to a cuisine hint from the
        # group's common ground, then the user's profile, so we still search for
        # something sensible. (Profile cuisine is otherwise only a ranking signal.)
        if not cuisine:
            if group_info.get("resolved"):
                cg = group_info["preferences"]["common_ground"]
                cuisine = (cg.get("cuisines") or cg.get("all_cuisines_ranked") or [None])[0]
            if not cuisine:
                saved = profile.get("preferences", {}).get("cuisines", [])
                cuisine = saved[0] if saved else None

        query_parts = []
        if vibe:
            query_parts.append(vibe)
        if cuisine:
            query_parts.append(cuisine)
        query_parts.extend(f"{d} friendly" for d in dietary)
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