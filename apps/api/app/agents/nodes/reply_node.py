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
    last_places = state.get("last_places", [])

    reply = gemini.write_conversational_reply(
        message=state["message"],
        history=state.get("history", []),
        last_places=last_places,
        user_name=(state.get("user_profile") or {}).get("name"),
    )

    # Keep the previous recommendations on screen so the venue cards persist
    # while the user asks follow-up questions about them.
    return {
        "places": last_places,
        "reply": reply,
    }