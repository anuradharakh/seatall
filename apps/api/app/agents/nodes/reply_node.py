from app.agents.state import ChatState
from app.services.gemini_service import GeminiService


gemini = GeminiService()


def reply_node(state: ChatState):
    state["reply"] = gemini.write_reply(
        message=state["message"],
        preferences=state["preferences"],
        places=state["consensus"]["top_matches"],
    )
    return {
    "reply": state["reply"]
}


def general_reply_node(state: ChatState):
    state["places"] = []
    state["reply"] = (
        "I can help you plan restaurants, events, and group outings. "
        "Try asking: 'Find casual Japanese restaurants in Chicago tonight.'"
    )
    return {
    "reply": state["reply"]
}