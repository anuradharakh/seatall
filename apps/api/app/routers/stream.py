"""Server-Sent Events: one stream per browser tab carrying all of the user's conversations.

`user_id` is a query parameter until real login lands (S12): EventSource cannot set headers.
"""

import asyncio
import json
import os
from collections import deque

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse

from app.chat import events
from app.chat.broker import broker
from app.db.models import User
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.security.current_user import CurrentUser, OwnAccount

router = APIRouter(prefix="/api/me", tags=["stream"])

SEEN = 1000   # recently sent message ids, to drop duplicates between replay and live


def heartbeat_seconds() -> float:
    return float(os.getenv("SEATALL_HEARTBEAT_SECONDS", "25"))


def _sse(message: dict) -> str:
    return f"id: {message['id']}\nevent: message\ndata: {json.dumps(message)}\n\n"


async def _stream(user_id: str, last_id: int | None):
    sub = broker.subscribe(user_id)          # subscribe before replaying so nothing falls in the gap
    sent, order = set(), deque()

    def mark(message_id: int) -> bool:
        if message_id in sent:
            return False
        sent.add(message_id)
        order.append(message_id)
        if len(order) > SEEN:
            sent.discard(order.popleft())
        return True

    try:
        yield "retry: 3000\n\n"
        if last_id is not None:
            for message in await asyncio.to_thread(events.messages_after, user_id, last_id):
                if mark(message["id"]):
                    yield _sse(message)
        while not sub.overflowed:
            try:
                message = await asyncio.wait_for(sub.queue.get(), timeout=heartbeat_seconds())
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            if mark(message["id"]):
                yield _sse(message)
    finally:
        broker.unsubscribe(sub)


@router.get("/stream")
async def stream(user_id: CurrentUser, last_event_id: str | None = Header(default=None)):
    uid = _uuid(user_id)
    with session_scope() as s:
        if uid is None or s.get(User, uid) is None:
            raise HTTPException(status_code=403, detail="Unknown user")
    last = int(last_event_id) if last_event_id and last_event_id.isdigit() else None
    return StreamingResponse(
        _stream(str(uid), last),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
