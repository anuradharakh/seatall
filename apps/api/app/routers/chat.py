"""Chat endpoints. `user_id` is a query parameter until real login lands (S12)."""

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from app.chat import dispatch, reads, reply_classifier, service
from app.chat.service import ChatError
from app.memory import moods
from app.security.current_user import CurrentUser, OwnAccount

router = APIRouter(prefix="/api/conversations", tags=["chat"])

_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422}


class MarkRead(BaseModel):
    up_to: int | None = None           # the newest message id the person has seen; none = the chat's newest


class NewMessage(BaseModel):
    text: str
    client_msg_id: str | None = None
    user_timezone: str | None = None   # the sender's device zone, for "tomorrow" in the agent's replies
    mood_id: str | None = None         # the saved mood this request came from: its words go to the agent, not the chat


def _raise(exc: ChatError):
    raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{conversation_id}/messages")
def post_message(conversation_id: str, body: NewMessage, user_id: CurrentUser, background: BackgroundTasks):
    try:
        message, created, kind = service.post_message(user_id, conversation_id, body.text, body.client_msg_id)
    except ChatError as exc:
        _raise(exc)
    answers = False
    if created:
        # what runs next: the agent, the plan offer's yes, "Plan it again", or the speak gate (app/chat/dispatch.py)
        note = moods.agent_note(user_id, body.mood_id)
        (fn, args), answers = dispatch.next_step(conversation_id, user_id, message, kind, body.user_timezone, note)
        if fn is not None:
            background.add_task(fn, *args)
    if created and kind != "assistant" and not message["mentions_agent"] and reply_classifier.shadow_backend():
        # Shadow mode only: logs a second opinion next to `answers`, never changes it (S21f).
        background.add_task(reply_classifier.shadow, conversation_id, user_id, message["id"], message["text"], bool(answers))
    return {"message": message, "created": created}


@router.get("/{conversation_id}/messages")
def get_messages(conversation_id: str, user_id: CurrentUser, before: int | None = None, limit: int = service.DEFAULT_PAGE):
    try:
        return service.list_messages(user_id, conversation_id, before, limit)
    except ChatError as exc:
        _raise(exc)


@router.post("/{conversation_id}/read")
def post_read(conversation_id: str, user_id: CurrentUser, body: MarkRead | None = None):
    """Mark the chat read up to a message (unread counts, UX refresh B1). Only people in the chat."""
    try:
        return reads.mark_read(user_id, conversation_id, body.up_to if body else None)
    except ChatError as exc:
        _raise(exc)
