# app/agents/nodes/profile_node.py
# Resolves who the plan is with — a named group the user belongs to AND/OR
# individual friends mentioned by name anywhere in the conversation — then
# aggregates everyone's preferences and detects conflicts. Referencing a friend
# is treated just like referencing a group: their prefs are pulled in and
# reconciled.

from app.agents.state import ChatState
from app.data.mock_users import MOCK_USERS
from app.services.user_db import get_user_profile, find_mentioned_users
from app.services.group_resolver import (
    resolve_group_name,
    aggregate_group_preferences,
    get_group_availability,
    format_group_summary,
)


def _conversation_text(state: ChatState) -> str:
    """User-stated text across the whole conversation (names persist across turns)."""
    parts = [
        t["text"] for t in (state.get("history") or [])
        if t.get("role") == "user" and t.get("text")
    ]
    parts.append(state.get("message", ""))
    return "\n".join(parts)


def profile_node(state: ChatState):
    user_id = state["user_id"]
    profile = get_user_profile(user_id) or {}
    convo = _conversation_text(state)

    group = resolve_group_name(user_id, convo)
    friend_ids = [u["user_id"] for u in find_mentioned_users(convo, exclude_user_id=user_id)]

    member_ids = list(group["member_ids"]) if group else []
    group_name = group["name"] if group else None
    for fid in friend_ids:
        if fid not in member_ids:
            member_ids.append(fid)
    if user_id not in member_ids:
        member_ids.insert(0, user_id)

    others = [m for m in member_ids if m != user_id]

    if not others:
        return {"user_profile": profile, "group_info": {"resolved": False}}

    prefs = aggregate_group_preferences(member_ids)
    availability = get_group_availability(member_ids)

    if not group_name:
        names = [MOCK_USERS.get(m, {}).get("name", m) for m in others]
        group_name = (
            " & ".join(names) if len(names) <= 2
            else f"{names[0]} + {len(names) - 1} others"
        )

    summary = format_group_summary(
        {"name": group_name, "member_ids": member_ids}, prefs, availability
    )

    return {
        "user_profile": profile,
        "group_info": {
            "resolved": True,
            "group_id": group["group_id"] if group else "ad_hoc",
            "group_name": group_name,
            "member_ids": member_ids,
            "member_count": len(member_ids),
            "preferences": prefs,
            "availability": availability,
            "summary": summary,
        },
    }
