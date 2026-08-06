# app/services/user_db.py
# User profile lookups and preference defaults builder.
# Works with MOCK_USERS and MOCK_GROUPS from data/mock_users.py.
# In production, replace with real database queries.

import re
import time

from app.data.mock_users import MOCK_USERS, MOCK_GROUPS
from app.state.memory import RECENT_CONTACTS, GUEST_PREFS
from typing import Optional


def get_user_profile(user_id: str) -> dict | None:
    """Return a user's full profile dict, or None if not found."""
    return MOCK_USERS.get(user_id)


def get_user_groups_list(user_id: str) -> list[dict]:
    """Return all groups the user belongs to, with each member's name resolved."""
    result = []
    for g in MOCK_GROUPS.values():
        if user_id in g["member_ids"]:
            members = [
                {"user_id": uid, "name": MOCK_USERS.get(uid, {}).get("name", uid)}
                for uid in g["member_ids"]
            ]
            result.append({
                "group_id": g["group_id"],
                "name": g["name"],
                "member_ids": g["member_ids"],
                "member_count": len(g["member_ids"]),
                "members": members,
            })
    return result


def find_mentioned_users(message: str, exclude_user_id: str | None = None) -> list[dict]:
    """Match known users whose name is mentioned in the message (word-boundary)."""
    msg = message or ""
    found = []
    for uid, u in MOCK_USERS.items():
        if uid == exclude_user_id:
            continue
        name = (u.get("name") or "").strip()
        if not name or name.lower() == "guest":
            continue
        if re.search(rf"\b{re.escape(name)}\b", msg, flags=re.IGNORECASE):
            found.append({"user_id": uid, "name": name})
    return found


def unknown_participant_names(names: list[str], user_id: str | None = None) -> list[str]:
    """Names the parser heard that don't map to any SeatAll user.

    These are people invited to the plan who aren't on SeatAll, so we have no
    preferences for them. Returns them deduped, in first-seen order, preserving
    the original casing so we can address them by name.
    """
    known = {
        (u.get("name") or "").strip().lower()
        for u in MOCK_USERS.values()
        if (u.get("name") or "").strip().lower() not in ("", "guest")
    }
    self_name = ((MOCK_USERS.get(user_id or "") or {}).get("name") or "").strip().lower()

    seen, unknown = set(), []
    for raw in names or []:
        n = (raw or "").strip()
        key = n.lower()
        if not n or key == self_name or key in known or key in seen:
            continue
        seen.add(key)
        unknown.append(n)
    return unknown


def _is_seatall_name(name: str) -> bool:
    key = (name or "").strip().lower()
    return any(
        key == (u.get("name") or "").strip().lower()
        for u in MOCK_USERS.values()
        if (u.get("name") or "").strip().lower() not in ("", "guest")
    )


def store_guest_prefs(group_id: str, guests: list, user_id: str | None = None) -> None:
    """Persist preferences the user stated in chat for off-SeatAll people.

    Merges into any existing record for that name (new dietary/cuisines accumulate).
    Skips real SeatAll users — they carry their own profile.
    """
    if not group_id or not guests:
        return
    store = GUEST_PREFS.setdefault(group_id, {})
    for g in guests:
        g = g if isinstance(g, dict) else (g.model_dump() if hasattr(g, "model_dump") else dict(g))
        name = (g.get("name") or "").strip()
        key = name.lower()
        if not name or _is_seatall_name(name):
            continue
        rec = store.setdefault(
            key,
            {"name": name, "cuisines": [], "dietary": [], "avoid": [], "budget_per_person": None},
        )
        for field in ("cuisines", "dietary", "avoid"):
            for v in (g.get(field) or []):
                if v not in rec[field]:
                    rec[field].append(v)
        if g.get("budget_per_person"):
            rec["budget_per_person"] = g["budget_per_person"]
        rec["name"] = name  # keep latest casing


def get_guest_records(group_id: str, names: list[str] | None = None) -> list[dict]:
    """Return stored guest records for a conversation. If names is given, only the
    guests whose name matches (case-insensitive)."""
    store = GUEST_PREFS.get(group_id, {})
    if names is None:
        return list(store.values())
    wanted = {(n or "").strip().lower() for n in names}
    return [rec for key, rec in store.items() if key in wanted]


def record_recent_contacts(user_id: str, people: list[dict]) -> None:
    """Record people the user just planned with, most-recent-first, deduped."""
    if not user_id or not people:
        return
    lst = RECENT_CONTACTS.setdefault(user_id, [])
    now = time.time()
    for p in people:
        pid = p.get("user_id")
        if not pid or pid == user_id:
            continue
        lst[:] = [x for x in lst if x["user_id"] != pid]
        lst.insert(0, {"user_id": pid, "name": p.get("name"), "ts": now})
    del lst[20:]  # cap history


def get_recent_contacts(user_id: str, limit: int = 8) -> list[dict]:
    """Return the people the user most recently planned with."""
    lst = RECENT_CONTACTS.get(user_id, [])
    return [{"user_id": x["user_id"], "name": x["name"]} for x in lst[:limit]]


def build_profile_defaults(user_id: str) -> dict:
    """
    Build a defaults dict from the user profile.
    Used by the intent parser as fallback values when the user
    doesn't specify something in the conversation.
    """
    profile = get_user_profile(user_id)
    if not profile:
        return {}

    prefs = profile.get("preferences", {})
    dietary = prefs.get("dietary", [])
    vibes = prefs.get("vibe", [])
    budget = prefs.get("budget_per_person")

    special_requests = ", ".join(dietary) if dietary else None

    # Keep atmosphere/budget/diet (soft narrowing + hard constraints), but NOT a
    # single favorite cuisine — cuisines are ranked across ALL of them in scoring,
    # otherwise every search would collapse to the user's first cuisine.
    return {
        "user_id": user_id,
        "location_area": "Chicago",
        "venue_preferences": {
            "atmosphere": vibes[0] if vibes else None,
            "budget_min": budget,
            "budget_max": budget,
        },
        "special_requests": special_requests,
    }
