# app/agents/nodes/reservation_node.py
# Annotates the ranked picks with best-effort reservation availability + an
# OpenTable deep link for the plan's date / time / party size.

from app.agents.state import ChatState
from app.services.reservation_service import check_reservations


def reservation_node(state: ChatState):
    consensus = state.get("consensus", {}) or {}
    top = consensus.get("top_matches", []) or []
    if not top:
        return {}

    prefs = state.get("preferences", {}) or {}
    annotated = check_reservations(
        top,
        date=prefs.get("date_time"),
        time_of_day=prefs.get("time_of_day"),
        party_size=prefs.get("group_size"),
        city=prefs.get("city"),
    )

    new_consensus = dict(consensus)
    new_consensus["top_matches"] = annotated
    # Keep `places` (what the UI renders) in sync with the annotated matches.
    return {"consensus": new_consensus, "places": annotated}
