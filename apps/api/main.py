from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.schemas.chat import ChatRequest
from app.agents.graph import chat_graph
from app.state.memory import GROUP_MEMORY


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
        "preferences": {},
        "places": [],
        "reply": "",
    })

    return {
        "reply": result["reply"],
        "extracted_preferences": result["preferences"],
        "places": result["places"],
        "group_memory": group,
    }


@app.get("/groups/{group_id}")
def get_group(group_id: str):
    return GROUP_MEMORY.get(group_id, {})