from typing import TypedDict, List, Dict, Any

class ChatState(TypedDict):
    group_id: str
    user_id: str
    message: str

    user_profile: Dict[str, Any]

    intent: str
    should_search_places: bool

    preferences: Dict[str, Any]

    availability: Dict[str, Any]

    places: List[Dict[str, Any]]

    consensus: Dict[str, Any]

    reply: str

availability: Dict[str, Any]
consensus: Dict[str, Any]