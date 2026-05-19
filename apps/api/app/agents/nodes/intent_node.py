# app/agents/nodes/intent_node.py
# WHAT CHANGED:
# Before:  just classified intent as a string (restaurant_search, general_chat, etc.)
# Now:     still classifies intent, but ALSO runs the structured intent parser
#          to extract BookingRequest fields, using profile or group defaults as fallback.

import json

from app.agents.state import ChatState
from app.services.gemini_service import GeminiService
from app.services.user_db import build_profile_defaults
from app.services.group_resolver import format_group_defaults_for_parser

gemini = GeminiService()


def safe_json_loads(text: str) -> dict:
    try:
        cleaned = text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(cleaned)
    except Exception:
        return {
            "intent": "general_chat",
            "should_search_places": False,
        }


def intent_node(state: ChatState):
    message = state["message"]
    user_id = state["user_id"]
    group_info = state.get("group_info", {})

    # ── Step 1: Classify intent (same as before) ──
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
- If the user asks for restaurants, dining, food, brunch, cafes, or places to eat → restaurant_search
- If the user mentions a group and wants to plan something → group_planning (also set should_search_places: true)
- If the user asks for concerts, shows, sports, activities → event_search
- If the user asks to change/cancel a booking → booking_update / booking_cancel
- If just chatting → general_chat

User message:
{message}
"""

    response = gemini.client.models.generate_content(
        model=gemini.model,
        contents=prompt,
    )

    routed = safe_json_loads(response.text)
    intent = routed.get("intent", "general_chat")
    should_search = routed.get("should_search_places", False)

    # If a group was resolved in profile_node, override to group_planning
    if group_info.get("resolved") and intent in ("restaurant_search", "general_chat"):
        intent = "group_planning"
        should_search = True

    # ── Step 2: Extract structured preferences ──
    # Choose defaults: group if group resolved, otherwise individual profile
    if group_info.get("resolved"):
        defaults = format_group_defaults_for_parser(group_info["preferences"])
    else:
        defaults = build_profile_defaults(user_id)

    preferences = gemini.extract_preferences(message, profile_defaults=defaults)

    # If group is resolved, inject group size and dietary
    if group_info.get("resolved"):
        prefs_data = group_info["preferences"]
        cg = prefs_data.get("common_ground", {})

        if not preferences.get("group_size"):
            preferences["group_size"] = prefs_data["member_count"]
        if not preferences.get("dietary"):
            preferences["dietary"] = cg.get("dietary_restrictions", [])
        if not preferences.get("avoid"):
            preferences["avoid"] = cg.get("avoid", [])

    return {
        "intent": intent,
        "should_search_places": should_search,
        "preferences": preferences,
    }