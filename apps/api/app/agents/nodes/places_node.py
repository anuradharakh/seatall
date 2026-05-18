from app.agents.state import ChatState
from app.services.gemini_service import GeminiService
from app.services.places_service import PlacesService


gemini = GeminiService()
places = PlacesService()


def places_node(state: ChatState):
    preferences = gemini.extract_preferences(state["message"])
    state["preferences"] = preferences

    profile = state.get("user_profile", {})
    profile_preferences = profile.get("preferences", {})

    cuisine = preferences.get("cuisine")
    vibe = preferences.get("vibe")
    dietary = preferences.get("dietary", [])

    if not cuisine:
        saved_cuisines = profile_preferences.get("cuisines", [])
        cuisine = saved_cuisines[0] if saved_cuisines else None

    query_parts = []

    if vibe:
        query_parts.append(vibe)

    if cuisine:
        query_parts.append(cuisine)

    if dietary:
        query_parts.extend(dietary)

    query_parts.append("restaurants")

    query = " ".join(query_parts)
    city = preferences.get("city") or "Chicago"

    results = places.search_restaurants(
        query=query,
        city=city,
        max_results=5,
    )

    return {
        "preferences": preferences,
        "places": results,
    }