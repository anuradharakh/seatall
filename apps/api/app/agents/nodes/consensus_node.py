from app.agents.state import ChatState


def consensus_node(state: ChatState):
    places = state.get("places", [])

    ranked_places = []

    for idx, place in enumerate(places):
        score = 100 - (idx * 5)

        ranked_places.append({
            **place,
            "group_match_score": score,
        })

    state["consensus"] = {
        "top_matches": ranked_places
    }

    return {
    "consensus": {
        "top_matches": ranked_places
    }
}