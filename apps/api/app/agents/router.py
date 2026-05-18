from app.agents.state import ChatState


def route_after_intent(state: ChatState):
    if state["should_search_places"]:
        return "search_places"

    return "general_reply"