from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.schemas.chat import ChatRequest
from app.agents.graph import chat_graph
from app.state.memory import GROUP_MEMORY
from app.services.user_db import get_user_profile, get_user_groups_list
from app.services.group_resolver import (
    resolve_group_name,
    aggregate_group_preferences,
    get_group_availability_range,
)
from app.data.mock_users import MOCK_USERS, MOCK_GROUPS

app = FastAPI(title="SeatAll POC API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/users")
def list_users():
    return list(MOCK_USERS.values())

@app.get("/users/{user_id}")
def get_user(user_id: str):
    profile = get_user_profile(user_id)
    if not profile:
        return {"error": "user_not_found"}
    return profile


@app.get("/users/{user_id}/groups")
def get_user_groups(user_id: str):
    return get_user_groups_list(user_id)


@app.post("/chat")
def chat(req: ChatRequest):
    # Track group conversation memory
    group = GROUP_MEMORY.setdefault(req.group_id, {"messages": []})
    group["messages"].append({
        "user_id": req.user_id,
        "message": req.message,
    })

    # Build the initial state for the graph
    result = chat_graph.invoke({
        "group_id": req.group_id,
        "user_id": req.user_id,
        "message": req.message,
        "user_profile": {},
        "intent": "",
        "should_search_places": False,
        "preferences": {},
        "group_info": {},
        "availability": {},
        "places": [],
        "consensus": {},
        "reply": "",
    })

    return {
        "reply": result["reply"],
        "intent": result["intent"],
        "extracted_preferences": result["preferences"],
        "group_info": result["group_info"],
        "availability": result["availability"],
        "consensus": result["consensus"],
        "places": result["places"],
        "group_memory": group,
    }


@app.get("/groups/{group_id}")
def get_group(group_id: str):
    return GROUP_MEMORY.get(group_id, {})