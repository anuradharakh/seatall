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
    is_food_context,
    scrub_dietary_from_requests,
)
from app.services.user_db import (
    build_profile_defaults,
    unknown_participant_names,
    store_guest_prefs,
    get_guest_records,
)
from app.services.group_resolver import (
    format_group_defaults_for_parser,
    guest_prefs_to_profile,
    build_group_info_with_guests,
)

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
    scalar = "|".join(
        str(prefs.get(k) or "")
        for k in ("search_query", "city", "date_time", "time_of_day", "group_size", "budget")
    )
    # Include the group's dietary/avoid so adding a guest's needs ("Jordan is vegan")
    # counts as a changed plan and re-triggers the search/ranking.
    lists = "|".join(
        ",".join(sorted(str(x).lower() for x in (prefs.get(k) or [])))
        for k in ("dietary", "avoid")
    )
    return f"{scalar}|{lists}"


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
        # Relative dates ("this Sunday") resolve on the USER's calendar, not the
        # server's — they may be planning from another time zone.
        user_tz=state.get("user_timezone"),
    )

    # Dietary needs only matter when the outing is about food. For a cocktail bar,
    # a movie, etc. we don't silently pull in someone's "vegetarian" and filter on
    # it. The parser sometimes echoes a profile diet into special_requests even for
    # a bar — scrub it here so it can't resurface in the search or the reply. An
    # explicit non-food need (wheelchair, dog, kids) is preserved.
    food_context = is_food_context(booking.booking_type)
    if not food_context:
        booking.special_requests = scrub_dietary_from_requests(booking.special_requests)

    # Preferences the user typed for people who aren't on SeatAll ("Jordan is vegan").
    # Persist them, then fold everyone we have prefs for (SeatAll members + these
    # guests) back into group_info so search + scoring account for them this turn.
    group_id = state.get("group_id")
    store_guest_prefs(group_id, booking.guest_preferences, user_id)
    plan_names = list(booking.friend_names or []) + [
        g.name for g in (booking.guest_preferences or [])
    ]
    guest_records = get_guest_records(group_id, plan_names) if plan_names else []
    guest_names_with_prefs = {r["name"].strip().lower() for r in guest_records}
    if guest_records:
        seatall_ids = group_info.get("member_ids") if group_resolved else [user_id]
        named_group = group_info.get("group_name") if group_info.get("group_id") not in (None, "ad_hoc") else None
        group_info = build_group_info_with_guests(
            user_id=user_id,
            member_ids=list(seatall_ids or [user_id]),
            guest_profiles=[guest_prefs_to_profile(r) for r in guest_records],
            group_name=named_group,
            group_id=group_info.get("group_id") or "ad_hoc",
        )
        group_resolved = True

    preferences = booking_to_preferences(booking)

    # Fill participants' size + dietary/avoid from the resolved group/friends,
    # or from the user's own profile when planning solo — so needs are applied
    # (search + scoring) without depending on the LLM restating them.
    if group_resolved:
        cg = group_info["preferences"].get("common_ground", {})
        if not preferences.get("group_size"):
            preferences["group_size"] = group_info["preferences"]["member_count"]
        if food_context and not preferences.get("dietary"):
            preferences["dietary"] = cg.get("dietary_restrictions", [])
        if food_context and not preferences.get("avoid"):
            preferences["avoid"] = cg.get("avoid", [])
    else:
        prof_prefs = (state.get("user_profile") or {}).get("preferences", {}) or {}
        if food_context and not preferences.get("dietary"):
            preferences["dietary"] = prof_prefs.get("dietary", []) or []
        if food_context and not preferences.get("avoid"):
            preferences["avoid"] = prof_prefs.get("avoid", []) or []

    planning = has_booking_intent(booking) or group_resolved
    missing = missing_slots(booking, group_resolved)
    sig = _signature(preferences)
    asked_participants = bool(state.get("asked_participants"))

    # People named in the plan who aren't on SeatAll AND whose prefs we still don't
    # have — plan with who we know and offer (once) to add their prefs. Once the user
    # tells us a guest's prefs, they drop off this list and the offer stops.
    unknown = [
        n for n in unknown_participant_names(booking.friend_names, user_id)
        if n.strip().lower() not in guest_names_with_prefs
    ]
    asked_unknown = bool(state.get("asked_unknown")) or not unknown

    base = {
        "preferences": preferences,
        "booking": booking.model_dump() if hasattr(booking, "model_dump") else booking.dict(),
        "group_info": group_info,
        "needs_clarification": False,
        "missing_slots": [],
        "last_search_signature": last_sig,
        "asked_participants": asked_participants,
        "unknown_participants": unknown,
        "asked_unknown": asked_unknown,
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

    # More than one person, but we only know the count — not WHO. Ask once so we
    # can pull the other people's preferences and find a place that works for all
    # of them. Asked only once: if they don't name anyone (e.g. a +1 who isn't on
    # SeatAll), we proceed with just the head count next turn.
    party = booking.party_size or 0
    needs_names = (
        party > 1
        and not (booking.friend_names)
        and not group_resolved
        and not asked_participants
    )
    if needs_names:
        return {
            **base,
            "intent": "clarify",
            "should_search_places": False,
            "needs_clarification": True,
            "missing_slots": ["who_names"],
            "asked_participants": True,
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
