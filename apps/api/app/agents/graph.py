from langgraph.graph import StateGraph, END

from app.agents.state import ChatState
from app.agents.router import route_after_intent

from app.agents.nodes.profile_node import profile_node
from app.agents.nodes.intent_node import intent_node
from app.agents.nodes.places_node import places_node
from app.agents.nodes.reply_node import reply_node, general_reply_node


builder = StateGraph(ChatState)

builder.add_node("load_profile", profile_node)
builder.add_node("intent_router", intent_node)
builder.add_node("search_places", places_node)
builder.add_node("generate_reply", reply_node)
builder.add_node("general_reply", general_reply_node)

builder.set_entry_point("load_profile")

builder.add_edge("load_profile", "intent_router")

builder.add_conditional_edges(
    "intent_router",
    route_after_intent,
    {
        "search_places": "search_places",
        "general_reply": "general_reply",
    },
)

builder.add_edge("search_places", "generate_reply")
builder.add_edge("generate_reply", END)
builder.add_edge("general_reply", END)

chat_graph = builder.compile()