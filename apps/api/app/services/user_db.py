# app/services/user_db.py
# User profile lookups and preference defaults builder.
# People and groups come from Postgres via app/data/directory.py.


from app.data.directory import MOCK_USERS, MOCK_GROUPS
from typing import Optional


def get_user_profile(user_id: str) -> dict | None:
    """Return a user's full profile dict, or None if not found."""
    return MOCK_USERS.get(user_id)


def get_user_groups_list(user_id: str) -> list[dict]:
    """Active groups the user is an active member of, with members, role and schedule."""
    from app.data.directory import USERS, GUESTS
    from app.services.resolution import groups_for
    result = []
    for g in groups_for(user_id):
        active = [m for m in g["members"] if m["status"] == "active"]
        my_role = next(m["role"] for m in g["members"] if m["user_id"] == user_id)
        result.append({
            "group_id": g["group_id"],
            "name": g["name"],
            "type": g["type"],
            "aliases": g["aliases"],
            "recurring": g["recurring"],
            "chat_id": g["chat_id"],
            "my_role": my_role,
            "member_ids": [m["user_id"] for m in active],
            "member_count": len(active),
            "members": [
                {"user_id": m["user_id"], "role": m["role"],
                 "name": (USERS.get(m["user_id"]) or GUESTS.get(m["user_id"]) or {}).get("name", m["user_id"])}
                for m in active
            ],
            "pending_ids": [m["user_id"] for m in g["members"] if m["status"] == "invited"],
        })
    return result


def find_mentioned_users(message: str, exclude_user_id: str | None = None) -> list[dict]:
    """SeatAll friends of `exclude_user_id` clearly mentioned in the message.

    Resolves by id within the user's friends (handles, full names, unique first
    names). A first name shared by two friends is NOT guessed — the ReAct tool asks.
    """
    from app.services.resolution import resolve_people
    if not exclude_user_id:
        return []
    r = resolve_people(exclude_user_id, message or "")
    return [
        {"user_id": uid, "name": MOCK_USERS[uid]["name"]}
        for uid in r["matched"] if uid in MOCK_USERS
    ]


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


def store_guest_prefs(group_id: str, guests: list, user_id: str | None = None, plan_id: str | None = None, on_plan=None) -> None:
    """Persist preferences the user stated in chat for off-SeatAll people (on the chat's plan).

    Merges into any existing record for that name (new dietary/cuisines accumulate).
    Skips real SeatAll users — they carry their own profile.
    """
    from app.memory import chat_guests
    if not group_id or not guests:
        return
    keep = []
    for g in guests:
        g = g if isinstance(g, dict) else (g.model_dump() if hasattr(g, "model_dump") else dict(g))
        name = (g.get("name") or "").strip()
        if not name:
            continue
        # Skip only people this user actually knows on SeatAll (they carry their own
        # profile). A stranger who happens to share a SeatAll user's name is a guest.
        if user_id:
            from app.services.resolution import resolve_people
            r = resolve_people(user_id, name)
            if r["matched"] or r["ambiguous"]:
                continue
        elif _is_seatall_name(name):
            continue
        keep.append(g)
    chat_guests.save(group_id, user_id or "", keep, plan_id, on_plan)


def get_guest_records(group_id: str, names: list[str] | None = None, plan_id: str | None = None) -> list[dict]:
    """Stored people for this chat's plan. If names is given, only those whose name matches
    (case-insensitive)."""
    from app.memory import chat_guests
    return chat_guests.records(group_id, names, plan_id)


def get_recent_contacts(user_id: str, limit: int = 8) -> list[dict]:
    """The people the user most recently planned with (derived from their plans)."""
    from app.persistence import contacts
    return contacts.recent(user_id, limit)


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
