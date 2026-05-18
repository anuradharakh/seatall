from langgraph.graph import StateGraph, END

from app.agents.state import ChatState
from app.agents.router import route_after_intent

from app.agents.nodes.profile_node import profile_node
from app.agents.nodes.intent_node import intent_node
from app.agents.nodes.places_node import places_node
from app.agents.nodes.reply_node import (
    reply_node,
    general_reply_node,
)
from app.agents.nodes.availability_node import availability_node
from app.agents.nodes.consensus_node import consensus_node


builder = StateGraph(ChatState)

builder.add_node("load_profile", profile_node)
builder.add_node("intent_router", intent_node)

builder.add_node("availability_agent", availability_node)
builder.add_node("planning_agent", places_node)

builder.add_node("consensus_agent", consensus_node)

builder.add_node("generate_reply", reply_node)
builder.add_node("general_reply", general_reply_node)

builder.set_entry_point("load_profile")

builder.add_edge("load_profile", "intent_router")

builder.add_conditional_edges(
    "intent_router",
    route_after_intent,
    {
        "search_places": "planning_agent",
        "general_reply": "general_reply",
    },
)

# parallel-style fan out
builder.add_edge("intent_router", "availability_agent")

# merge
builder.add_edge("availability_agent", "consensus_agent")
builder.add_edge("planning_agent", "consensus_agent")

builder.add_edge("consensus_agent", "generate_reply")

builder.add_edge("generate_reply", END)
builder.add_edge("general_reply", END)

chat_graph = builder.compile()