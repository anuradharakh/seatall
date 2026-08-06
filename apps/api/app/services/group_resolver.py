# app/services/group_resolver.py
# Group name resolution, preference aggregation, conflict detection, availability.

from collections import Counter
from app.data.mock_users import MOCK_USERS, MOCK_GROUPS
from typing import Optional


# ── 1. Resolve group name from natural language ──────────────────────────────

def resolve_group_name(user_id: str, message: str) -> dict | None:
    """
    Match a natural language message to an actual group.
    Only returns groups the user belongs to.

    Example: "plan dinner with my seatall team" → seatall_team group
    """
    message_lower = message.lower()

    best_match = None
    best_score = 0

    for g in MOCK_GROUPS.values():
        # Only groups the user belongs to
        if user_id not in g["member_ids"]:
            continue

        name_lower = g["name"].lower()
        name_words = name_lower.split()

        # Require the FULL group name to appear (every word), so a generic word like
        # "dinner" in "dinner this Saturday" doesn't accidentally match "Dinner Duo".
        if all(word in message_lower for word in name_words):
            if len(name_words) > best_score:
                best_score = len(name_words)
                best_match = g

    return best_match


def guest_prefs_to_profile(guest: dict) -> dict:
    """Turn a stored guest-preferences record into a profile-like dict the
    aggregator understands."""
    return {
        "name": guest.get("name"),
        "preferences": {
            "cuisines": guest.get("cuisines") or [],
            "dietary": guest.get("dietary") or [],
            "avoid": guest.get("avoid") or [],
            "budget_per_person": guest.get("budget_per_person"),
            "vibe": [],
        },
    }


def build_group_info_with_guests(
    user_id: str,
    member_ids: list[str],
    guest_profiles: list[dict],
    group_name: str = None,
    group_id: str = "ad_hoc",
) -> dict:
    """Build the group_info block for a plan that mixes SeatAll members with
    off-SeatAll guests (people the user described in chat). member_ids are the
    SeatAll users; guest_profiles are profile-like dicts for everyone else.
    Availability covers only the SeatAll members (guests have no calendar)."""
    prefs = aggregate_group_preferences(member_ids, extra_profiles=guest_profiles)
    availability = get_group_availability(member_ids)

    others = [MOCK_USERS.get(m, {}).get("name", m) for m in member_ids if m != user_id]
    guest_names = [g["name"] for g in guest_profiles]
    all_others = [n for n in (others + guest_names) if n]

    if not group_name:
        group_name = (
            " & ".join(all_others) if len(all_others) <= 2
            else f"{all_others[0]} + {len(all_others) - 1} others"
        )

    summary = format_group_summary(
        {"name": group_name, "member_ids": member_ids}, prefs, availability
    )

    return {
        "resolved": True,
        "group_id": group_id,
        "group_name": group_name,
        "member_ids": member_ids,
        "member_count": prefs["member_count"],
        "preferences": prefs,
        "availability": availability,
        "summary": summary,
    }


def get_user_groups(user_id: str) -> list[dict]:
    """Return all groups the user belongs to with member count."""
    result = []
    for g in MOCK_GROUPS.values():
        if user_id in g["member_ids"]:
            result.append({
                "group_id": g["group_id"],
                "name": g["name"],
                "member_count": len(g["member_ids"]),
            })
    return result


# ── 2. Aggregate group member preferences ────────────────────────────────────

def aggregate_group_preferences(member_ids: list[str], extra_profiles: list[dict] = None) -> dict:
    """
    Collect all members' preferences and find common ground + conflicts.

    extra_profiles: profile-like dicts for people not in MOCK_USERS (e.g. off-SeatAll
    guests the user described in chat). Each is {"user_id"?, "name", "preferences": {...}}.

    Returns:
        {
            "member_count": int,
            "members": [{"user_id", "name"}, ...],
            "common_ground": { cuisines, dietary, budget_range, vibes, avoid },
            "conflicts": [ { type, description, details }, ... ]
        }
    """
    profiles = [MOCK_USERS[uid] for uid in member_ids if uid in MOCK_USERS]
    profiles = profiles + list(extra_profiles or [])
    if not profiles:
        return {"error": "No valid profiles found."}

    # ── Cuisines: rank by popularity ──
    all_cuisines = []
    member_cuisines = {}
    for p in profiles:
        cuisines = p.get("preferences", {}).get("cuisines", [])
        all_cuisines.extend(cuisines)
        member_cuisines[p["name"]] = cuisines

    cuisine_counts = Counter(all_cuisines)
    common_cuisines = [c for c, count in cuisine_counts.most_common() if count >= 2]

    # ── Dietary: UNION (must accommodate everyone) ──
    all_dietary = set()
    member_dietary = {}
    for p in profiles:
        dietary = p.get("preferences", {}).get("dietary", [])
        all_dietary.update(dietary)
        if dietary:
            member_dietary[p["name"]] = dietary

    # ── Avoid: UNION (respect everyone's avoids) ──
    all_avoid = set()
    for p in profiles:
        avoid = p.get("preferences", {}).get("avoid", [])
        all_avoid.update(avoid)

    # ── Budget: find overlap ──
    budgets = []
    member_budgets = {}
    for p in profiles:
        budget = p.get("preferences", {}).get("budget_per_person")
        if budget:
            budgets.append(budget)
            member_budgets[p["name"]] = budget

    budget_min = min(budgets) if budgets else None
    budget_max = max(budgets) if budgets else None
    # Conflict if spread is too wide (>50% difference)
    budget_conflict = (
        budget_min and budget_max and budget_max > budget_min * 2
    )

    # ── Vibes: rank by popularity ──
    all_vibes = []
    for p in profiles:
        all_vibes.extend(p.get("preferences", {}).get("vibe", []))
    vibe_counts = Counter(all_vibes)
    ranked_vibes = [v for v, _ in vibe_counts.most_common()]

    # ── Build result ──
    result = {
        "member_count": len(profiles),
        "members": [
            {"user_id": p.get("user_id", f"guest:{p['name']}"), "name": p["name"]}
            for p in profiles
        ],
        "common_ground": {
            "cuisines": common_cuisines,
            "all_cuisines_ranked": [c for c, _ in cuisine_counts.most_common()],
            "dietary_restrictions": sorted(all_dietary),
            "avoid": sorted(all_avoid),
            "budget_range": {
                "min": budget_min,
                "max": budget_max,
                "has_conflict": budget_conflict,
            },
            "vibes": ranked_vibes,
        },
        "conflicts": [],
    }

    # ── Detect conflicts ──
    if not common_cuisines:
        result["conflicts"].append({
            "type": "cuisine",
            "description": "No overlapping cuisine preferences.",
            "details": member_cuisines,
        })

    if budget_conflict:
        result["conflicts"].append({
            "type": "budget",
            "description": (
                f"Wide budget gap: ${budget_min} to ${budget_max}/person. "
                f"May need to compromise."
            ),
            "details": member_budgets,
        })

    return result


# ── 3. Availability ──────────────────────────────────────────────────────────

def get_group_availability(member_ids: list[str]) -> dict:
    """
    Get each member's busy slots and find common free windows.
    Uses mock calendar data from MOCK_USERS.
    """
    per_member = {}
    all_busy = []

    for uid in member_ids:
        profile = MOCK_USERS.get(uid, {})
        name = profile.get("name", uid)
        calendar = profile.get("calendar", {})
        busy = calendar.get("mock_busy_slots", [])
        connected = calendar.get("connected", False)

        per_member[name] = {
            "connected": connected,
            "busy_slots": busy,
        }
        all_busy.extend(busy)

    # Members without calendar connected
    not_connected = [
        name for name, info in per_member.items()
        if not info["connected"]
    ]

    return {
        "per_member": per_member,
        "all_busy_slots": list(set(all_busy)),
        "not_connected": not_connected,
        "note": (
            f"{', '.join(not_connected)} {'has' if len(not_connected) == 1 else 'have'} "
            f"not connected {'their' if len(not_connected) > 1 else 'a'} calendar."
        ) if not_connected else "All members have calendars connected.",
    }


def get_group_availability_range(member_ids: list[str], days_ahead: int = 7) -> dict:
    """Wrapper that returns availability for the group."""
    return get_group_availability(member_ids)


# ── 4. Format for agent context ──────────────────────────────────────────────

def format_group_summary(group: dict, prefs: dict, availability: dict = None) -> str:
    """Format group info as natural language for the chat agent."""
    lines = []
    lines.append(f"Group: {group['name']} ({prefs['member_count']} members)")
    lines.append(f"Members: {', '.join(m['name'] for m in prefs['members'])}")

    cg = prefs["common_ground"]

    if cg["cuisines"]:
        lines.append(f"Cuisines everyone enjoys: {', '.join(cg['cuisines'])}")
    else:
        lines.append(f"All cuisines mentioned: {', '.join(cg['all_cuisines_ranked'])}")
        lines.append("No single cuisine works for everyone — will need to negotiate.")

    if cg["dietary_restrictions"]:
        lines.append(f"Must accommodate: {', '.join(cg['dietary_restrictions'])}")

    if cg["avoid"]:
        lines.append(f"Avoid: {', '.join(cg['avoid'])}")

    budget = cg["budget_range"]
    if budget["has_conflict"]:
        lines.append(f"Budget spread: ${budget['min']}–${budget['max']}/person (wide gap)")
    elif budget["min"] and budget["max"]:
        lines.append(f"Budget range: ${budget['min']}–${budget['max']}/person")

    if cg["vibes"]:
        lines.append(f"Preferred vibes: {', '.join(cg['vibes'][:3])}")

    if availability:
        busy = availability.get("all_busy_slots", [])
        if busy:
            lines.append(f"Known busy times: {', '.join(busy)}")
        if availability.get("not_connected"):
            lines.append(f"Note: {availability['note']}")

    if prefs["conflicts"]:
        lines.append("\nConflicts:")
        for c in prefs["conflicts"]:
            lines.append(f"  ⚠️ {c['type'].title()}: {c['description']}")

    return "\n".join(lines)


def format_group_defaults_for_parser(prefs: dict) -> dict:
    """Convert aggregated group preferences into intent parser defaults format."""
    cg = prefs["common_ground"]
    budget = cg["budget_range"]

    dietary = cg.get("dietary_restrictions", [])
    avoid = cg.get("avoid", [])
    special_parts = dietary + [f"avoid {a}" for a in avoid]

    # Keep the group's common atmosphere + budget + everyone's dietary/avoid.
    # We deliberately omit a single cuisine — cuisines are ranked across ALL
    # members in scoring, so the search isn't collapsed to one cuisine.
    return {
        "user_id": None,
        "location_area": "Chicago",
        "venue_preferences": {
            "atmosphere": cg["vibes"][0] if cg["vibes"] else None,
            "budget_min": budget["min"] if not budget["has_conflict"] else None,
            "budget_max": budget["max"] if not budget["has_conflict"] else None,
        },
        "special_requests": ", ".join(special_parts) if special_parts else None,
    }
