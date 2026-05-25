# app/agents/nodes/clarify_node.py
# Asks the user for the missing essentials (what / when / who) instead of guessing.

from app.agents.state import ChatState
from app.services.gemini_service import GeminiService

gemini = GeminiService()


def clarify_node(state: ChatState):
    reply = gemini.write_clarifying_question(
        message=state["message"],
        booking=state.get("booking", {}),
        missing=state.get("missing_slots", []),
        user_name=(state.get("user_profile") or {}).get("name"),
    )
    # No search yet — keep the recommendation list clear while we gather details.
    return {"reply": reply, "places": []}
