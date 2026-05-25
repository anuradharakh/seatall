from app.agents.state import ChatState

# ── Preference-weighted group match scoring ──────────────────────────────────
# Each venue is scored 0–100 on how well it fits the group's actual preferences
# (dietary, cuisine, budget, quality) instead of just its position in Google's
# results. Weights are normalized over whichever factors we have data for, so a
# missing signal neither helps nor hurts. An "avoid" hit applies a penalty.

WEIGHTS = {
    "rating": 0.30,
    "dietary": 0.30,
    "cuisine": 0.20,
    "budget": 0.20,
}

# Google Places (new API) price-level enum → numeric tier.
PRICE_TIER = {
    "PRICE_LEVEL_FREE": 0,
    "PRICE_LEVEL_INEXPENSIVE": 1,
    "PRICE_LEVEL_MODERATE": 2,
    "PRICE_LEVEL_EXPENSIVE": 3,
    "PRICE_LEVEL_VERY_EXPENSIVE": 4,
}

SCORE_FLOOR = 45
SCORE_CEIL = 98


def _price_tier(price_level):
    if price_level is None:
        return None
    if isinstance(price_level, int):
        return max(0, min(4, price_level))
    return PRICE_TIER.get(price_level)


def _budget_tier(budget_per_person):
    if not budget_per_person:
        return None
    if budget_per_person <= 20:
        return 1
    if budget_per_person <= 40:
        return 2
    if budget_per_person <= 70:
        return 3
    return 4


def _collect_preferences(state: ChatState) -> dict:
    """Merge group common-ground, the user's profile, and the message's extracted
    preferences into one 'what the group wants' view."""
    extracted = state.get("preferences", {}) or {}
    group_info = state.get("group_info", {}) or {}
    profile_prefs = (state.get("user_profile", {}) or {}).get("preferences", {}) or {}

    cuisines, dietary, avoid = set(), set(), set()
    budget_target = None

    # Individual profile
    for c in profile_prefs.get("cuisines", []) or []:
        cuisines.add(c.lower())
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


def _score_place(place: dict, wanted: dict) -> tuple[int, list]:
    haystack = f"{place.get('type', '')} {place.get('name', '')}".lower()
    factors = {}   # name -> (value 0..1, weight)
    reasons = []

    # Quality (rating)
    rating = place.get("rating")
    if rating is not None:
        factors["rating"] = (max(0.0, min(1.0, rating / 5.0)), WEIGHTS["rating"])
        if rating >= 4.5:
            reasons.append(f"Highly rated ({rating}★)")

    # Dietary — we only have a vegetarian signal from Places
    veg_needed = any(d in ("vegetarian", "vegan") for d in wanted["dietary"])
    if veg_needed:
        veg = place.get("vegetarian")
        if veg is True:
            factors["dietary"] = (1.0, WEIGHTS["dietary"])
            reasons.append("Serves vegetarian food")
        elif veg is False:
            factors["dietary"] = (0.15, WEIGHTS["dietary"])
            reasons.append("No vegetarian options listed")
        else:
            factors["dietary"] = (0.6, WEIGHTS["dietary"])  # unknown

    # Cuisine match
    if wanted["cuisines"]:
        matched = next((c for c in wanted["cuisines"] if c and c in haystack), None)
        if matched:
            factors["cuisine"] = (1.0, WEIGHTS["cuisine"])
            reasons.append(f"{matched.title()} cuisine")
        else:
            factors["cuisine"] = (0.45, WEIGHTS["cuisine"])

    # Budget fit
    target_tier = _budget_tier(wanted["budget_target"])
    place_tier = _price_tier(place.get("price_level"))
    if target_tier is not None and place_tier is not None:
        diff = abs(place_tier - target_tier)
        factors["budget"] = (max(0.0, 1 - diff / 3), WEIGHTS["budget"])
        if diff == 0:
            reasons.append("Fits the group's budget")

    # Combine active factors (weight-normalized)
    if factors:
        total_w = sum(w for _, w in factors.values())
        base = sum(v * w for v, w in factors.values()) / total_w
    else:
        base = 0.65  # nothing to go on

    # Avoid penalty
    avoid_hit = next((a for a in wanted["avoid"] if a and a in haystack), None)
    if avoid_hit:
        base *= 0.35
        reasons.append(f"Includes {avoid_hit} (someone avoids it)")

    score = round(SCORE_FLOOR + base * (SCORE_CEIL - SCORE_FLOOR))
    score = max(SCORE_FLOOR, min(SCORE_CEIL, score))
    return score, reasons


def consensus_node(state: ChatState):
    places = state.get("places", []) or []
    wanted = _collect_preferences(state)

    scored = []
    for place in places:
        score, reasons = _score_place(place, wanted)
        scored.append({
            **place,
            "group_match_score": score,
            "match_reasons": reasons,
        })

    # Best fit first; break ties by rating then review count for stability.
    scored.sort(
        key=lambda p: (
            p["group_match_score"],
            p.get("rating") or 0,
            p.get("review_count") or 0,
        ),
        reverse=True,
    )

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
