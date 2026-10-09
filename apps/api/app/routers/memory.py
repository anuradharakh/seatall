"""What SeatAll remembers about you. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, HTTPException

from app.memory import suggestions
from app.memory.suggestions import SuggestionError

router = APIRouter(prefix="/api/me", tags=["memory"])
_STATUS = {"not_found": 404, "conflict": 409, "invalid": 422}


def _resolve(user_id: str, suggestion_id: str, accept: bool):
    try:
        return suggestions.resolve(user_id, suggestion_id, accept)
    except SuggestionError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.get("/suggestions")
def get_suggestions(user_id: str):
    return {"suggestions": suggestions.list_pending(user_id)}


@router.post("/suggestions/{suggestion_id}/accept")
def accept(suggestion_id: str, user_id: str):
    return _resolve(user_id, suggestion_id, True)


@router.post("/suggestions/{suggestion_id}/dismiss")
def dismiss(suggestion_id: str, user_id: str):
    return _resolve(user_id, suggestion_id, False)
