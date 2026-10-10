from typing import TypedDict, List, Dict, Any


class ChatState(TypedDict):
    # ── Input ──
    group_id: str
    user_id: str
    message: str

    # IANA zone of the device that sent this message (e.g. "America/New_York").
    # Decides what "today"/"next Thursday" mean for this user; clock times stay on
    # the venue's zone. Empty falls back to the venue's.
    user_timezone: str

    # ── Conversation memory (prior turns + last recommendation) ──
    history: List[Dict[str, Any]]
    # A private chat's own conversation, kept in its checkpoint thread (a group chat's history
    # is read from the messages table instead, because other members write to it).
    transcript: List[Dict[str, Any]]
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

    # Whether we've already asked who's joining (party > 1). Asked once, then we
    # stop pestering and plan with whatever we know.
    asked_participants: bool

    # Names in the plan that aren't on SeatAll (so we have no preferences for them).
    # We still plan with who we know and, once, offer to add their prefs / invite them.
    unknown_participants: List[str]

    # Whether we've already offered to add/invite the unknown participants, so the
    # offer is made once instead of on every follow-up turn.
    asked_unknown: bool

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