from typing import TypedDict, List, Dict, Any
from langgraph.graph import StateGraph, END

from app.services.gemini_service import GeminiService
from app.services.places_service import PlacesService
from app.data.mock_users import MOCK_USERS

gemini = GeminiService()
places = PlacesService()


class ChatState(TypedDict):
    group_id: str
    user_id: str
    message: str
    user_profile: Dict[str, Any]
    preferences: Dict[str, Any]
    places: List[Dict[str, Any]]
    reply: str

def profile_node(state: ChatState):
    user_profile = MOCK_USERS.get(state["user_id"], {})
    state["user_profile"] = user_profile
    return state

def extract_node(state: ChatState):
    state["preferences"] = gemini.extract_preferences(state["message"])
    return state


def places_node(state: ChatState):
    prefs = state["preferences"]
    profile = state.get("user_profile", {})
    profile_prefs = profile.get("preferences", {})

    cuisine = prefs.get("cuisine")
    vibe = prefs.get("vibe")
    dietary = prefs.get("dietary", [])

    if not cuisine:
        saved_cuisines = profile_prefs.get("cuisines", [])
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

    city = prefs.get("city") or "Chicago"

    state["places"] = places.search_restaurants(
        query=query,
        city=city,
        max_results=5,
    )

    return state


def reply_node(state: ChatState):
    state["reply"] = gemini.write_reply(
        message=state["message"],
        preferences=state["preferences"],
        places=state["places"],
    )
    return state


builder = StateGraph(ChatState)

builder.set_entry_point("load_profile")

builder.add_node("load_profile", profile_node)
builder.add_node("extract_preferences", extract_node)
builder.add_node("search_places", places_node)
builder.add_node("generate_reply", reply_node)

builder.add_edge("load_profile", "extract_preferences")
builder.add_edge("extract_preferences", "search_places")
builder.add_edge("search_places", "generate_reply")
builder.add_edge("generate_reply", END)

chat_graph = builder.compile()