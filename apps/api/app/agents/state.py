from typing import TypedDict, List, Dict, Any


class ChatState(TypedDict):
    # ── Input ──
    group_id: str
    user_id: str
    message: str

    # ── Conversation memory (prior turns + last recommendation) ──
    history: List[Dict[str, Any]]
    last_places: List[Dict[str, Any]]

    # ── Profile ──
    user_profile: Dict[str, Any]

    # ── Intent ──
    intent: str
    should_search_places: bool

    # ── Structured booking request (parsed by IntentParser) ──
    booking: Dict[str, Any]

    # ── Clarification dialog ──
    needs_clarification: bool
    missing_slots: List[str]

    # Signature of the last plan we searched, so follow-ups about the same plan
    # stay conversational instead of re-triggering a search.
    last_search_signature: str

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