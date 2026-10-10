from langgraph.graph import StateGraph, END

from app.agents.state import ChatState
from app.persistence.checkpoint import get_checkpointer
from app.agents.router import route_after_intent

from app.agents.nodes.profile_node import profile_node
from app.agents.nodes.intent_node import intent_node
from app.agents.nodes.availability_node import availability_node
from app.agents.nodes.places_node import places_node
from app.agents.nodes.consensus_node import consensus_node
from app.agents.nodes.reservation_node import reservation_node
from app.agents.nodes.reply_node import reply_node, general_reply_node
from app.agents.nodes.clarify_node import clarify_node


builder = StateGraph(ChatState)

builder.add_node("load_profile", profile_node)
builder.add_node("intent_router", intent_node)
builder.add_node("availability_node", availability_node)
builder.add_node("planning_node", places_node)
builder.add_node("consensus_node", consensus_node)
builder.add_node("reservation_node", reservation_node)
builder.add_node("response_node", reply_node)
builder.add_node("general_reply", general_reply_node)
builder.add_node("clarify", clarify_node)

builder.set_entry_point("load_profile")

builder.add_edge("load_profile", "intent_router")

builder.add_conditional_edges(
    "intent_router",
    route_after_intent,
    {
        "restaurant_flow": "availability_node",
        "general_reply": "general_reply",
        "clarify": "clarify",
    },
)

# Restaurant branch
builder.add_edge("availability_node", "planning_node")
builder.add_edge("planning_node", "consensus_node")
builder.add_edge("consensus_node", "reservation_node")
builder.add_edge("reservation_node", "response_node")

# End branches
builder.add_edge("response_node", END)
builder.add_edge("general_reply", END)
builder.add_edge("clarify", END)

chat_graph = builder.compile(checkpointer=get_checkpointer())   # Postgres: same memory as the ReAct agent