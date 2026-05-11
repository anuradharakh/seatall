from pydantic import BaseModel
from typing import Optional


class ChatRequest(BaseModel):
    group_id: str = "demo_group"
    user_id: str = "friend_1"
    message: str


class ChatResponse(BaseModel):
    reply: str
    extracted_preferences: dict
    places: list