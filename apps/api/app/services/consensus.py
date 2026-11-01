# app/services/consensus.py
# Pure preference-weighted venue scoring — no ChatState, no I/O. Given a list of
# venues and a "what the group wants" dict, score each 0–100 on fit (dietary,
# cuisine, budget, quality) and return them ranked best-first.
#
# This is the engine behind both the old consensus_node and the new rank_venues
# tool, so the two stay identical.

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

# Places that are mostly meat: hard for a vegetarian or vegan even when the menu has a side salad (Places types and
# the words in a name). Everything else is fine: a mixed menu with vegan options is what most groups want.
MEAT_FIRST = ("steak_house", "steakhouse", "steak house", "barbecue", "bbq", "churrascaria", "brazilian_steakhouse")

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
    target_tier = _budget_tier(wanted.get("budget_target"))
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
    elif veg_needed and any(m in haystack for m in MEAT_FIRST):
        base *= 0.35                                      # ranked down, never removed: the group still decides
        reasons.append("Mostly meat: few vegetarian choices")

    score = round(SCORE_FLOOR + base * (SCORE_CEIL - SCORE_FLOOR))
    score = max(SCORE_FLOOR, min(SCORE_CEIL, score))
    return score, reasons


def score_and_rank(places: list, wanted: dict) -> list:
    """Score every venue against `wanted` and return them ranked best-first.

    wanted = {
        "cuisines": set[str], "dietary": set[str], "avoid": set[str],
        "budget_target": int | None,
    }
    Each returned venue is the original dict plus `group_match_score` and
    `match_reasons`.
    """
    wanted = {
        "cuisines": set(wanted.get("cuisines") or []),
        "dietary": set(wanted.get("dietary") or []),
        "avoid": set(wanted.get("avoid") or []),
        "budget_target": wanted.get("budget_target"),
    }

    scored = []
    for place in places or []:
        score, reasons = _score_place(place, wanted)
        scored.append({**place, "group_match_score": score, "match_reasons": reasons})

    # Best fit first; break ties by rating then review count for stability.
    scored.sort(
        key=lambda p: (
            p["group_match_score"],
            p.get("rating") or 0,
            p.get("review_count") or 0,
        ),
        reverse=True,
    )
    return scored
