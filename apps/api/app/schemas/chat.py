from pydantic import BaseModel
from typing import Optional


# ── API Request / Response ────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    group_id: str = "demo_group"
    user_id: str                      # who is sending: a real SeatAll user (A3; S12 login replaces the user picker)
    message: str
    # The IANA timezone of the device sending this message (e.g. "America/New_York").
    # Decides what "today"/"tomorrow"/"next Thursday" mean for THIS user — someone
    # planning a Chicago dinner from Florida has their own calendar date. Optional:
    # an older client that omits it falls back to the venue's zone.
    user_timezone: Optional[str] = None
    # The past plan whose "Plan it again" opened this private chat (first reply only): the agent is told what
    # SeatAll had just asked (app/chat/again.py)
    again_plan_id: Optional[str] = None
    # The saved mood this message came from ("Find places"): the agent is told its typed words, never shown in a chat
    mood_id: Optional[str] = None
