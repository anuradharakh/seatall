# app/agents/nodes/intent_node.py
# Parses the WHOLE conversation (not just the latest message) into a structured
# BookingRequest, so details given earlier (who, when, cuisine…) are never
# forgotten. Routing:
#   - clarify        : planning, but an essential slot (what/when/who) is missing
#   - search         : a new or *changed* plan that's complete enough to recommend
#   - general_reply  : greeting, small talk, or a follow-up about the SAME plan
#                      already recommended (compared via a search signature)

from app.agents.state import ChatState
from app.schemas.chat import BookingRequest
from app.services.intent_parser import (
    IntentParser,
    booking_to_preferences,
    has_booking_intent,
    missing_slots,
)
from app.services.user_db import build_profile_defaults
from app.services.group_resolver import format_group_defaults_for_parser

parser = IntentParser()


def _conversation_text(state: ChatState) -> str:
    lines = []
    for turn in (state.get("history") or []):
        text = (turn.get("text") or "").strip()
        if not text:
            continue
        who = "User" if turn.get("role") == "user" else "Assistant"
        lines.append(f"{who}: {text}")
    lines.append(f"User: {state.get('message', '')}")
    return "\n".join(lines)


def _signature(prefs: dict) -> str:
    return "|".join(
        str(prefs.get(k) or "")
        for k in ("search_query", "city", "date_time", "group_size", "budget")
    )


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
    user_id = state["user_id"]
    group_info = state.get("group_info", {}) or {}
    group_resolved = bool(group_info.get("resolved"))
    last_sig = state.get("last_search_signature") or ""

    # Parser defaults: group common ground when friends/group are present, else profile.
    if group_resolved:
        defaults = format_group_defaults_for_parser(group_info["preferences"])
    else:
        defaults = build_profile_defaults(user_id)

    booking = parser.parse(
        user_id=user_id,
        conversation=_conversation_text(state),
        profile_defaults=defaults,
    )

    preferences = booking_to_preferences(booking)

    # Fill participants' size + dietary/avoid from the resolved group/friends,
    # or from the user's own profile when planning solo — so dietary needs are
    # always applied (search + scoring), not dependent on the LLM restating them.
    if group_resolved:
        cg = group_info["preferences"].get("common_ground", {})
        if not preferences.get("group_size"):
            preferences["group_size"] = group_info["preferences"]["member_count"]
        if not preferences.get("dietary"):
            preferences["dietary"] = cg.get("dietary_restrictions", [])
        if not preferences.get("avoid"):
            preferences["avoid"] = cg.get("avoid", [])
    else:
        prof_prefs = (state.get("user_profile") or {}).get("preferences", {}) or {}
        if not preferences.get("dietary"):
            preferences["dietary"] = prof_prefs.get("dietary", []) or []
        if not preferences.get("avoid"):
            preferences["avoid"] = prof_prefs.get("avoid", []) or []

    planning = has_booking_intent(booking) or group_resolved
    missing = missing_slots(booking, group_resolved)
    sig = _signature(preferences)

    base = {
        "preferences": preferences,
        "booking": booking.model_dump() if hasattr(booking, "model_dump") else booking.dict(),
        "needs_clarification": False,
        "missing_slots": [],
        "last_search_signature": last_sig,
    }

    # No planning intent at all -> conversational (greeting / follow-up question).
    if not planning:
        return {**base, "intent": "general_chat", "should_search_places": False}

    # Planning, but still missing an essential -> ask for it.
    if missing:
        return {
            **base,
            "intent": "clarify",
            "should_search_places": False,
            "needs_clarification": True,
            "missing_slots": missing,
        }

    # Complete. Re-search only when the plan is new or changed; an unchanged plan
    # means this is a follow-up about it -> keep it conversational.
    if sig and sig == last_sig:
        return {**base, "intent": "general_chat", "should_search_places": False}

    return {
        **base,
        "intent": _intent_label(booking, group_resolved),
        "should_search_places": True,
        "last_search_signature": sig,
    }
