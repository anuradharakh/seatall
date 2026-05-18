from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.schemas.chat import ChatRequest
from app.agents.graph import chat_graph
from app.state.memory import GROUP_MEMORY
from app.data.mock_users import MOCK_USERS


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
    return MOCK_USERS.get(user_id, {"error": "user_not_found"})


@app.post("/chat")
def chat(req: ChatRequest):
    group = GROUP_MEMORY.setdefault(req.group_id, {"messages": []})
    group["messages"].append({
        "user_id": req.user_id,
        "message": req.message,
    })

    result = chat_graph.invoke({
        "group_id": req.group_id,
        "user_id": req.user_id,
        "message": req.message,
        "user_profile": {},
        "intent": "",
        "should_search_places": False,
        "preferences": {},
        "availability": {},
        "places": [],
        "consensus": {},
        "reply": "",
    })

    return {
        "reply": result["reply"],
        "intent": result["intent"],
        "extracted_preferences": result["preferences"],
        "availability": result["availability"],
        "consensus": result["consensus"],
        "places": result["places"],
        "group_memory": group,
    }


@app.get("/groups/{group_id}")
def get_group(group_id: str):
    return GROUP_MEMORY.get(group_id, {})