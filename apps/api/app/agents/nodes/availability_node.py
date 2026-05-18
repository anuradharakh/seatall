from app.agents.state import ChatState


def availability_node(state: ChatState):
    profile = state.get("user_profile", {})
    calendar = profile.get("calendar", {})

    state["availability"] = {
        "connected": calendar.get("connected", False),
        "busy_slots": calendar.get("mock_busy_slots", []),
    }

    return {
    "availability": {
        "connected": calendar.get("connected", False),
        "busy_slots": calendar.get("mock_busy_slots", []),
    }
}