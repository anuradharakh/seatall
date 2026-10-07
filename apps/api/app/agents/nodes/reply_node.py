from app.agents.state import ChatState
from app.services.gemini_service import GeminiService
from app.services.user_db import get_user_profile


gemini = GeminiService()


def _preference_mismatches(state: ChatState, group_info: dict) -> list:
    """Companions whose known cuisines don't include the explicitly requested one."""
    requested = (state.get("preferences", {}).get("cuisine") or "").strip().lower()
    if not requested or not group_info.get("resolved"):
        return []

    flags = []
    for m in group_info.get("preferences", {}).get("members", []):
        if m["user_id"] == state["user_id"]:
            continue  # the requester themselves
        prof = get_user_profile(m["user_id"]) or {}
        cuisines = [c.lower() for c in prof.get("preferences", {}).get("cuisines", [])]
        if cuisines and requested not in cuisines:
            flags.append(m["name"])
    return flags


def reply_node(state: ChatState):
    top_matches = state.get("consensus", {}).get("top_matches", [])
    avail = state.get("availability", {}) or {}
    group_info = state.get("group_info", {}) or {}

    # Give the reply full group context: who's in the plan, their aggregated
    # preferences and any CONFLICTS (so it reconciles them), plus scheduling.
    parts = []
    if group_info.get("resolved") and group_info.get("summary"):
        parts.append(group_info["summary"])

    windows = avail.get("common_free_windows") or []
    if windows:
        parts.append(
            "Common free times (from connected calendars): "
            + "; ".join(w["label"] for w in windows[:4])
        )
    elif avail.get("not_connected"):
        parts.append(
            "Calendar not connected for: "
            + ", ".join(avail["not_connected"])
            + " — suggest a time but note it isn't confirmed against their calendar."
        )

    requested = (state.get("preferences", {}).get("cuisine") or "").strip()
    mismatches = _preference_mismatches(state, group_info)
    if mismatches and requested:
        parts.append(
            f"Heads-up: {requested.title()} is NOT in "
            f"{', '.join(mismatches)}'s usual cuisine preferences — mention this gently."
        )

    # Someone in the plan isn't on SeatAll, so we planned without their tastes.
    # Offer — once — to fold them in: either the user tells us their preferences,
    # or we send them a quick form. Make clear this is a provisional plan.
    unknown = state.get("unknown_participants") or []
    offer_unknown = bool(unknown) and not state.get("asked_unknown")
    if offer_unknown:
        who = " and ".join(unknown)
        parts.append(
            f"Note: {who} {'is' if len(unknown) == 1 else 'are'} not on SeatAll, so this "
            f"plan doesn't factor in their tastes yet. In ONE short line, tell the user "
            f"these picks are provisional and invite them to share {who}'s preferences "
            f"(what they like to eat, any dietary needs, budget) right here in chat so you "
            f"can refine the picks. Do NOT promise to send a form or a link."
        )

    group_context = "\n".join(parts) if parts else None
    user_name = (state.get("user_profile") or {}).get("name")

    reply = gemini.write_reply(
        message=state["message"],
        preferences=state["preferences"],
        places=top_matches,
        group_context=group_context,
        user_name=user_name,
    )

    out = {"reply": reply}
    if offer_unknown:
        # Don't make the same offer again on later turns.
        out["asked_unknown"] = True
    return out


def general_reply_node(state: ChatState):
    last_places = state.get("last_places", [])

    reply = gemini.write_conversational_reply(
        message=state["message"],
        history=state.get("history", []),
        last_places=last_places,
        user_name=(state.get("user_profile") or {}).get("name"),
    )

    # Keep the previous recommendations on screen so the venue cards persist
    # while the user asks follow-up questions about them.
    return {
        "places": last_places,
        "reply": reply,
    }