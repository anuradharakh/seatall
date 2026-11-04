"""Chat endpoints. `user_id` is a query parameter until real login lands (S12)."""

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from app.chat import again, agent_runner, gate, offer, reads, reply_classifier, service
from app.chat.service import ChatError

router = APIRouter(prefix="/api/conversations", tags=["chat"])

_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422}


class MarkRead(BaseModel):
    up_to: int | None = None           # the newest message id the person has seen; none = the chat's newest


class NewMessage(BaseModel):
    text: str
    client_msg_id: str | None = None
    user_timezone: str | None = None   # the sender's device zone, for "tomorrow" in the agent's replies


def _raise(exc: ChatError):
    raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{conversation_id}/messages")
def post_message(conversation_id: str, body: NewMessage, user_id: str, background: BackgroundTasks):
    try:
        message, created, kind = service.post_message(user_id, conversation_id, body.text, body.client_msg_id)
    except ChatError as exc:
        _raise(exc)
    again_waiting = again.pending(conversation_id) if created and kind == "group" else None
    if again_waiting and message["mentions_agent"]:
        # an @SeatAll reply to "Last time you did …" ("@SeatAll yes but Friday"): the agent is told what it offered
        background.add_task(agent_runner.run_for_message, conversation_id, user_id,
                            again.with_context(message["text"], again_waiting), body.user_timezone, message["id"])
        return {"message": message, "created": created}
    waiting = again_waiting or (offer.pending(conversation_id) if created and kind == "group" and not message["mentions_agent"] else None)
    if waiting and offer.says_yes(message["text"], waiting, user_id):
        # a yes to SeatAll's "Want me to start a plan for …?" (A4) or "Plan it again": whoever says yes starts it
        # and organizes
        background.add_task(offer.accept, conversation_id, user_id, waiting, body.user_timezone, message["id"])
        return {"message": message, "created": created}
    answers = (created and kind != "assistant" and not message["mentions_agent"]
               and agent_runner.answers_agent_question(conversation_id, user_id, message["id"], message["text"]))
    if created and (agent_runner.should_run(kind, message["mentions_agent"]) or answers):
        background.add_task(agent_runner.run_for_message, conversation_id, user_id, message["text"], body.user_timezone,
                            message["id"])
    elif created and kind in ("group", "plan"):
        # Not tagged and not an answer: Jev decides, live, whether it was meant for SeatAll (app/chat/gate.py).
        background.add_task(gate.gate_then_run, conversation_id, user_id, message["text"], body.user_timezone,
                            message["id"])
    if created and kind != "assistant" and not message["mentions_agent"] and reply_classifier.shadow_backend():
        # Shadow mode only: logs a second opinion next to `answers`, never changes it (S21f).
        background.add_task(reply_classifier.shadow, conversation_id, user_id, message["id"], message["text"], bool(answers))
    return {"message": message, "created": created}


@router.get("/{conversation_id}/messages")
def get_messages(conversation_id: str, user_id: str, before: int | None = None, limit: int = service.DEFAULT_PAGE):
    try:
        return service.list_messages(user_id, conversation_id, before, limit)
    except ChatError as exc:
        _raise(exc)


@router.post("/{conversation_id}/read")
def post_read(conversation_id: str, user_id: str, body: MarkRead | None = None):
    """Mark the chat read up to a message (unread counts, UX refresh B1). Only people in the chat."""
    try:
        return reads.mark_read(user_id, conversation_id, body.up_to if body else None)
    except ChatError as exc:
        _raise(exc)
