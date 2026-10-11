"""A2A ``message:send`` request validation (PACT §4.1) and reply building (§4.2)."""

from dataclasses import dataclass
from typing import Any

from app.errors import content_type_not_supported, invalid_params, task_not_found


TEXT_MEDIA_TYPES = {None, "text/plain"}
# Keys a text part may carry. Anything else (data, file, raw, url) is non-text.
TEXT_PART_KEYS = {"text", "mediaType", "metadata"}


@dataclass(frozen=True)
class InboundMessage:
    message_id: str
    context_id: str | None
    text: str


def parse_send_request(body: Any, *, max_chars: int) -> InboundMessage:
    """Validate a ``message:send`` body. ``configuration`` and ``metadata`` are ignored."""
    if not isinstance(body, dict) or not isinstance(body.get("message"), dict):
        raise invalid_params("Body must be a JSON object with a 'message' object.")
    message = body["message"]

    if message.get("taskId") is not None:
        raise task_not_found("taskId must be absent; this provider does not create tasks.")
    message_id = message.get("messageId")
    if not isinstance(message_id, str) or not message_id.strip():
        raise invalid_params("messageId must be a non-empty string.")
    if message.get("role") != "ROLE_USER":
        raise invalid_params("role must be ROLE_USER.")
    context_id = message.get("contextId")
    if context_id is not None and not isinstance(context_id, str):
        raise invalid_params("contextId must be a string.")

    parts = message.get("parts")
    if not isinstance(parts, list) or not parts:
        raise invalid_params("parts must be a non-empty list.")
    texts = []
    for part in parts:
        if not isinstance(part, dict):
            raise invalid_params("Each part must be an object.")
        if set(part) - TEXT_PART_KEYS or "text" not in part or part.get("mediaType") not in TEXT_MEDIA_TYPES:
            raise content_type_not_supported("Only text/plain parts are supported.")
        if not isinstance(part["text"], str):
            raise invalid_params("text must be a string.")
        texts.append(part["text"])

    text = "\n".join(t.strip() for t in texts if t.strip())
    if not text:
        raise invalid_params("At least one text part must be non-blank.")
    if len(text) > max_chars:
        raise invalid_params(f"Message text is longer than {max_chars} characters.")
    return InboundMessage(message_id=message_id, context_id=context_id, text=text)


def build_reply(*, reply_id: str, context_id: str, text: str, receipt: dict[str, Any]) -> dict[str, Any]:
    return {
        "message": {
            "messageId": reply_id,
            "contextId": context_id,
            "role": "ROLE_AGENT",
            "parts": [{"text": text}],
            "metadata": {"pact.receipt": receipt},
        }
    }
