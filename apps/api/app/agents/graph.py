from typing import TypedDict, List, Dict, Any
from langgraph.graph import StateGraph, END

from app.services.gemini_service import GeminiService
from app.services.places_service import PlacesService


gemini = GeminiService()
places = PlacesService()


class ChatState(TypedDict):
    group_id: str
    user_id: str
    message: str
    preferences: Dict[str, Any]
    places: List[Dict[str, Any]]
    reply: str


def extract_node(state: ChatState):
    state["preferences"] = gemini.extract_preferences(state["message"])
    return state


def places_node(state: ChatState):
    prefs = state["preferences"]
    query = prefs.get("search_query") or prefs.get("cuisine") or state["message"]
    city = prefs.get("city") or "Chicago"

    state["places"] = places.search_restaurants(query=query, city=city, max_results=5)
    return state


def reply_node(state: ChatState):
    state["reply"] = gemini.write_reply(
        message=state["message"],
        preferences=state["preferences"],
        places=state["places"],
    )
    return state


builder = StateGraph(ChatState)

builder.add_node("extract_preferences", extract_node)
builder.add_node("search_places", places_node)
builder.add_node("generate_reply", reply_node)

builder.set_entry_point("extract_preferences")
builder.add_edge("extract_preferences", "search_places")
builder.add_edge("search_places", "generate_reply")
builder.add_edge("generate_reply", END)

chat_graph = builder.compile()