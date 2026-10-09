"""Chat endpoints. `user_id` is a query parameter until real login lands (S12)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.chat import service
from app.chat.service import ChatError

router = APIRouter(prefix="/api/conversations", tags=["chat"])

_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422}


class NewMessage(BaseModel):
    text: str
    client_msg_id: str | None = None


def _raise(exc: ChatError):
    raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{conversation_id}/messages")
def post_message(conversation_id: str, body: NewMessage, user_id: str):
    try:
        message, created = service.post_message(user_id, conversation_id, body.text, body.client_msg_id)
    except ChatError as exc:
        _raise(exc)
    return {"message": message, "created": created}


@router.get("/{conversation_id}/messages")
def get_messages(conversation_id: str, user_id: str, before: int | None = None, limit: int = service.DEFAULT_PAGE):
    try:
        return service.list_messages(user_id, conversation_id, before, limit)
    except ChatError as exc:
        _raise(exc)
