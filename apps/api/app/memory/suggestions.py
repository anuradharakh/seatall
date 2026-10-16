"""Profile suggestions: "Save to profile?" taps (MEMORY.md §4.2, §6).

Only the person a suggestion is about can accept or dismiss it; nothing changes their
profile until they do.
"""

import uuid

from sqlalchemy import func, select

from app.data import directory
from app.db.models import MemorySuggestion
from app.db.session import session_scope
from app.memory.preferences import PreferenceError, _clean, apply_to_profile
from app.persistence.messages import _uuid


class SuggestionError(Exception):
    """`kind` is one of: not_found, conflict, invalid."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def _view(s: MemorySuggestion) -> dict:
    return {"id": str(s.id), "field": s.field, "value": s.value, "quote": s.quote, "status": s.status,
            "plan_id": str(s.plan_id) if s.plan_id else None, "created_at": s.created_at.isoformat()}


def list_pending(user_id: str) -> list[dict]:
    uid = _uuid(user_id)
    if uid is None:
        return []
    with session_scope() as s:
        rows = s.scalars(select(MemorySuggestion).where(
            MemorySuggestion.user_id == uid, MemorySuggestion.status == "pending").order_by(MemorySuggestion.created_at))
        return [_view(r) for r in rows]


def resolve(user_id: str, suggestion_id: str, accept: bool) -> dict:
    uid, sid = _uuid(user_id), _uuid(suggestion_id)
    with session_scope() as s:
        row = s.get(MemorySuggestion, sid) if sid else None
        if row is None or row.user_id != uid:                  # someone else's looks the same as missing
            raise SuggestionError("not_found", "Suggestion not found")
        if row.status != "pending":
            raise SuggestionError("conflict", f"Already {row.status}")
        if accept:
            try:
                apply_to_profile(s, uid, row.field, _clean(row.field, row.value.split(",")), "accepted_suggestion")
            except PreferenceError as exc:
                raise SuggestionError("invalid", str(exc))
        row.status = "accepted" if accept else "dismissed"
        row.resolved_at = func.now()
        s.flush()
        out = _view(row)
    if accept:
        directory.refresh()
    return out
