# app/agents/nodes/places_node.py
# Builds the venue search query and calls Google Places.
# The query stays BROAD on cuisine (cuisine is only included when the user named
# one) so the candidate pool isn't collapsed to a single cuisine — consensus_node
# ranks across everyone's full cuisine preferences. Everyone's dietary needs ARE
# applied to the query so the pool is appropriate.

from app.agents.state import ChatState
from app.services.places_service import PlacesService

places = PlacesService()


def places_node(state: ChatState):
    preferences = state.get("preferences", {}) or {}
    dietary = [d for d in (preferences.get("dietary") or []) if d]
    vibe = preferences.get("vibe")
    search_query = (preferences.get("search_query") or "").strip()

    if len(search_query.split()) >= 2:
        query = search_query
    else:
        # Broad fallback — atmosphere + dietary + venue type, NO single cuisine.
        parts = []
        if vibe:
            parts.append(vibe)
        parts.extend(f"{d} friendly" for d in dietary)
        parts.append("restaurants")
        query = " ".join(parts)

    # Guarantee everyone's dietary needs are in the actual Google query.
    lowered = query.lower()
    for d in dietary:
        if d.lower() not in lowered:
            query += f" {d} friendly"
            lowered = query.lower()

    city = preferences.get("city") or "Chicago"

    results = places.search_restaurants(query=query, city=city, max_results=5)

    return {"places": results}
