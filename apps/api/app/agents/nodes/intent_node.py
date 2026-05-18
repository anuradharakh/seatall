import json

from app.agents.state import ChatState
from app.services.gemini_service import GeminiService

gemini = GeminiService()


def safe_json_loads(text: str) -> dict:
    try:
        cleaned = text.strip()
        cleaned = cleaned.replace("```json", "").replace("```", "").strip()
        return json.loads(cleaned)
    except Exception:
        return {
            "intent": "general_chat",
            "should_search_places": False,
        }


def intent_node(state: ChatState):
    message = state["message"]

    prompt = f"""
You are the intent router for SeatAll, a social planning and booking assistant.

Classify the user's message.

Return ONLY valid JSON with this schema:
{{
  "intent": "restaurant_search" | "event_search" | "booking_update" | "booking_cancel" | "group_planning" | "general_chat",
  "should_search_places": true or false,
  "reason": "short explanation"
}}

Rules:
- If the user asks for restaurants, dining, food, brunch, cafes, nightlife food, late night bites, or places to eat, use restaurant_search.
- If the user asks for concerts, shows, sports, activities, or events, use event_search.
- If the user asks to change an existing booking, use booking_update.
- If the user asks to cancel an existing booking, use booking_cancel.
- If the user is just saying hello or chatting generally, use general_chat.

User message:
{message}
"""

    response = gemini.client.models.generate_content(
        model=gemini.model,
        contents=prompt,
    )

    routed = safe_json_loads(response.text)

    return {
        "intent": routed.get("intent", "general_chat"),
        "should_search_places": routed.get("should_search_places", False),
    }