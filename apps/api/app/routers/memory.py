"""What SeatAll remembers about you. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, HTTPException

from app.memory import notes, suggestions
from app.memory import store as store_mod
from app.persistence.messages import _uuid
from app.memory.suggestions import SuggestionError
from app.security.current_user import CurrentUser, OwnAccount

router = APIRouter(prefix="/api/me", tags=["memory"])
_STATUS = {"not_found": 404, "conflict": 409, "invalid": 422}


def _resolve(user_id: str, suggestion_id: str, accept: bool):
    try:
        return suggestions.resolve(user_id, suggestion_id, accept)
    except SuggestionError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.get("/suggestions")
def get_suggestions(user_id: CurrentUser):
    return {"suggestions": suggestions.list_pending(user_id)}


@router.post("/suggestions/{suggestion_id}/accept")
def accept(suggestion_id: str, user_id: CurrentUser):
    return _resolve(user_id, suggestion_id, True)


@router.post("/suggestions/{suggestion_id}/dismiss")
def dismiss(suggestion_id: str, user_id: CurrentUser):
    return _resolve(user_id, suggestion_id, False)


@router.get("/notes")
def get_notes(user_id: CurrentUser):
    """What SeatAll remembers about you (only you can see it)."""
    if _uuid(user_id) is None:
        raise HTTPException(status_code=403, detail="Unknown user")
    return {"notes": notes.list_notes(store_mod.get_store(), user_id)}


@router.delete("/notes/{key}")
def delete_note(key: str, user_id: CurrentUser):
    if _uuid(user_id) is None or not notes.delete_note(store_mod.get_store(), user_id, key):
        raise HTTPException(status_code=404, detail="Note not found")
    return {"deleted": True}


@router.get("/signals")
def get_signals(user_id: CurrentUser):
    """What SeatAll has learned from what you do (votes, outings, feedback)."""
    from sqlalchemy import select
    from app.db.models import UserSignal
    from app.db.session import session_scope
    uid = _uuid(user_id)
    if uid is None:
        raise HTTPException(status_code=403, detail="Unknown user")
    with session_scope() as s:
        rows = s.scalars(select(UserSignal).where(UserSignal.user_id == uid).order_by(UserSignal.weight.desc()))
        return {"signals": [{"signal": r.signal, "weight": float(r.weight), "evidence_count": r.evidence_count,
                             "last_seen_at": r.last_seen_at.isoformat()} for r in rows]}
