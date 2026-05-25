# app/agents/nodes/intent_node.py
# Parses ONLY what the user actually said into a BookingRequest (profile/group
# defaults are applied later in search + scoring, not here — so we can tell when
# the user has actually given us enough to act on).
#
# Decides between three routes:
#   - clarify       : user wants to plan but key slots (what/when/who) are missing
#   - restaurant_flow (search) : enough info to recommend
#   - general_reply : greeting / question about a previous result / small talk
#
# Supports a simple multi-turn clarification dialog: while we're waiting on the
# user to fill in details, their answers accumulate into a pending booking.

from app.agents.state import ChatState
from app.services.intent_parser import (
    IntentParser,
    booking_to_preferences,
    has_booking_intent,
    missing_slots,
    merge_booking_dicts,
)
from app.schemas.chat import BookingRequest

parser = IntentParser()


def _booking_dict(booking: BookingRequest) -> dict:
    return booking.model_dump() if hasattr(booking, "model_dump") else booking.dict()


def _intent_label(booking: BookingRequest, group_resolved: bool) -> str:
    if group_resolved:
        return "group_planning"
    bt = (booking.booking_type or "").lower()
    if bt == "nightlife":
        return "nightlife_search"
    if bt in ("cinema", "event"):
        return "event_search"
    return "restaurant_search"


def intent_node(state: ChatState):
    message = state["message"]
    user_id = state["user_id"]
    group_info = state.get("group_info", {}) or {}
    group_resolved = bool(group_info.get("resolved"))

    awaiting = bool(state.get("awaiting_clarification"))
    pending = state.get("pending_booking") or {}

    # Parse ONLY the user's message — no profile defaults — so the booking reflects
    # what they actually told us. (Defaults still inform the search + scoring.)
    current = parser.parse(user_id=user_id, conversation=message, profile_defaults=None)

    # Is this a planning turn? Either the message expresses booking intent, we're
    # mid-clarification, or it named a group.
    planning = has_booking_intent(current) or awaiting or group_resolved

    if not planning:
        # Greeting / follow-up question / small talk → conversational path.
        return {
            "intent": "general_chat",
            "should_search_places": False,
            "needs_clarification": False,
            "missing_slots": [],
            "preferences": booking_to_preferences(current),
            "booking": _booking_dict(current),
            "pending_booking": {},
            "awaiting_clarification": False,
        }

    # Accumulate this turn's answers onto anything we were already waiting on.
    merged_dict = merge_booking_dicts(pending, _booking_dict(current))
    merged = BookingRequest(**merged_dict)

    missing = missing_slots(merged, group_resolved)
    preferences = booking_to_preferences(merged)

    if missing:
        # Not enough yet — ask for the missing essentials and remember progress.
        return {
            "intent": "clarify",
            "should_search_places": False,
            "needs_clarification": True,
            "missing_slots": missing,
            "preferences": preferences,
            "booking": merged_dict,
            "pending_booking": merged_dict,
            "awaiting_clarification": True,
        }

    # Enough to recommend. Fill group size + dietary/avoid from the aggregate.
    if group_resolved:
        cg = group_info["preferences"].get("common_ground", {})
        if not preferences.get("group_size"):
            preferences["group_size"] = group_info["preferences"]["member_count"]
        if not preferences.get("dietary"):
            preferences["dietary"] = cg.get("dietary_restrictions", [])
        if not preferences.get("avoid"):
            preferences["avoid"] = cg.get("avoid", [])

    return {
        "intent": _intent_label(merged, group_resolved),
        "should_search_places": True,
        "needs_clarification": False,
        "missing_slots": [],
        "preferences": preferences,
        "booking": merged_dict,
        "pending_booking": {},
        "awaiting_clarification": False,
    }
