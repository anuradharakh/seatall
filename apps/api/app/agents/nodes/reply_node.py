from app.agents.state import ChatState
from app.services.gemini_service import GeminiService


gemini = GeminiService()


def reply_node(state: ChatState):
    top_matches = state.get("consensus", {}).get("top_matches", [])

    reply = gemini.write_reply(
        message=state["message"],
        preferences=state["preferences"],
        places=top_matches,
    )

    return {
        "reply": reply
    }


def general_reply_node(state: ChatState):
    return {
        "places": [],
        "reply": (
            "I can help you plan restaurants, events, and group outings. "
            "Try asking: 'Find casual Japanese restaurants in Chicago tonight.'"
        )
    }