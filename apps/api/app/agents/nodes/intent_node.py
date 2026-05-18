from app.agents.state import ChatState


def intent_node(state: ChatState):
    message = state["message"].lower()

    restaurant_keywords = [
        "restaurant",
        "restaurants",
        "food",
        "eat",
        "eats",
        "dinner",
        "lunch",
        "breakfast",
        "brunch",
        "cafe",
        "coffee",
        "bar",
        "nightlife",
        "late night",
        "bites",
        "burger",
        "pizza",
        "sushi",
        "ramen",
        "japanese",
        "italian",
        "mexican",
        "thai",
        "indian",
        "steak",
        "fine dining",
        "casual",
    ]

    if any(word in message for word in restaurant_keywords):
        state["intent"] = "restaurant_search"
        state["should_search_places"] = True

    elif "cancel" in message:
        state["intent"] = "booking_cancel"
        state["should_search_places"] = False

    elif "update" in message or "change" in message:
        state["intent"] = "booking_update"
        state["should_search_places"] = False

    else:
        state["intent"] = "general_chat"
        state["should_search_places"] = False

    return state