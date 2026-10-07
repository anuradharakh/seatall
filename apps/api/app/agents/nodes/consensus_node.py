from app.agents.state import ChatState
from app.services.intent_parser import is_food_context
from app.services.consensus import WEIGHTS, score_and_rank

# ── Preference-weighted group match scoring ──────────────────────────────────
# The scoring engine now lives in services/consensus.py (pure, reusable by the
# rank_venues tool). This node just gathers "what the group wants" from ChatState
# and delegates the actual scoring/ranking.


def _collect_preferences(state: ChatState) -> dict:
    """Merge group common-ground, the user's profile, and the message's extracted
    preferences into one 'what the group wants' view."""
    extracted = state.get("preferences", {}) or {}
    group_info = state.get("group_info", {}) or {}
    profile_prefs = (state.get("user_profile", {}) or {}).get("preferences", {}) or {}

    # Only weigh dietary fit when the outing is about food (a bar/movie shouldn't
    # be scored on "vegetarian"). Explicit dietary from the message still applies.
    food_context = is_food_context((state.get("booking") or {}).get("booking_type"))

    cuisines, dietary, avoid = set(), set(), set()
    budget_target = None

    # Individual profile
    for c in profile_prefs.get("cuisines", []) or []:
        cuisines.add(c.lower())
    if food_context:
        for d in profile_prefs.get("dietary", []) or []:
            dietary.add(d.lower())
        for a in profile_prefs.get("avoid", []) or []:
            avoid.add(a.lower())
    if profile_prefs.get("budget_per_person"):
        budget_target = profile_prefs["budget_per_person"]

    # Group common ground (takes priority for budget when resolved)
    if group_info.get("resolved"):
        cg = group_info.get("preferences", {}).get("common_ground", {}) or {}
        for c in cg.get("all_cuisines_ranked", []) or []:
            cuisines.add(c.lower())
        if food_context:
            for d in cg.get("dietary_restrictions", []) or []:
                dietary.add(d.lower())
            for a in cg.get("avoid", []) or []:
                avoid.add(a.lower())
        budget = cg.get("budget_range", {}) or {}
        if budget.get("min") and budget.get("max"):
            budget_target = (budget["min"] + budget["max"]) / 2

    # Message-extracted preferences (most specific to this request)
    if extracted.get("cuisine"):
        cuisines.add(str(extracted["cuisine"]).lower())
    for d in extracted.get("dietary", []) or []:
        dietary.add(str(d).lower())
    for a in extracted.get("avoid", []) or []:
        avoid.add(str(a).lower())

    return {
        "cuisines": cuisines,
        "dietary": dietary,
        "avoid": avoid,
        "budget_target": budget_target,
    }


def consensus_node(state: ChatState):
    places = state.get("places", []) or []
    wanted = _collect_preferences(state)
    scored = score_and_rank(places, wanted)

    return {
        # Carry the scored + ranked places forward so the API response (and the
        # UI cards) reflect real group fit, not Google's raw ordering.
        "places": scored,
        "consensus": {
            "top_matches": scored,
            "scoring": {
                "method": "preference_weighted",
                "weights": WEIGHTS,
                "considered": {
                    "cuisines": sorted(wanted["cuisines"]),
                    "dietary": sorted(wanted["dietary"]),
                    "avoid": sorted(wanted["avoid"]),
                    "budget_target": wanted["budget_target"],
                },
            },
        },
    }
