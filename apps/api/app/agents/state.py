from typing import TypedDict, List, Dict, Any


class ChatState(TypedDict):
    # ── Input ──
    group_id: str
    user_id: str
    message: str

    # ── Profile ──
    user_profile: Dict[str, Any]

    # ── Intent ──
    intent: str
    should_search_places: bool

    # ── Preferences (extracted from message + profile fallback) ──
    preferences: Dict[str, Any]

    # ── Group (resolved group, aggregated prefs, conflicts) ──
    group_info: Dict[str, Any]

    # ── Availability (per-member + common slots) ──
    availability: Dict[str, Any]

    # ── Places (search results from Google Places) ──
    places: List[Dict[str, Any]]

    # ── Consensus (ranked places after group scoring) ──
    consensus: Dict[str, Any]

    # ── Reply (final response to user) ──
    reply: str