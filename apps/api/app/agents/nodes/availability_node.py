# app/agents/nodes/availability_node.py
# Generic availability check — works for a single user or a whole group.
# Uses real Google Calendar free/busy when connected, mock calendars otherwise.

from app.agents.state import ChatState
from app.services.availability_service import get_availability


def availability_node(state: ChatState):
    group_info = state.get("group_info", {}) or {}

    if group_info.get("resolved"):
        user_ids = group_info.get("member_ids", [])
    else:
        user_ids = [state["user_id"]]

    return {"availability": get_availability(user_ids)}
