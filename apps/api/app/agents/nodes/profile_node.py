from app.agents.state import ChatState
from app.data.mock_users import MOCK_USERS


def profile_node(state: ChatState):
    state["user_profile"] = MOCK_USERS.get(state["user_id"], {})
    return state