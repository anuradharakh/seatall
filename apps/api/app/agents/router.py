from app.agents.state import ChatState


def route_after_intent(state: ChatState):
    if state["should_search_places"]:
        return "restaurant_flow"

    return "general_reply"