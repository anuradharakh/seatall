"""Who is this request from? The signed-in person, from the session cookie (S12b).

Every route that acts for a person reads them here and nowhere else. The old way, a `user_id` in the URL, is accepted only when
SEATALL_ALLOW_USER_ID_PARAM=true (the tests and scripts turn it on) and never in production.
"""

import os
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request

from app.security import sessions


def allow_user_id_param() -> bool:
    """Off unless SEATALL_ALLOW_USER_ID_PARAM=true, and always off in production."""
    if sessions.is_prod():
        return False
    return os.getenv("SEATALL_ALLOW_USER_ID_PARAM", "false").lower() in ("1", "true", "yes")


def user_from_request(request: Request, fallback: str | None = None) -> str:
    """The cookie's person. Without a valid cookie, `fallback` (a user id the caller sent) counts only while allow_user_id_param()."""
    person = sessions.user_for_token(request.cookies.get(sessions.COOKIE_NAME))
    if person:
        return person["id"]
    if fallback and allow_user_id_param():
        return fallback
    raise HTTPException(status_code=401, detail="Please sign in")


def current_user_id(request: Request, user_id: str | None = Query(default=None)) -> str:
    """The cookie wins; a `user_id` query parameter is the legacy fallback (see allow_user_id_param)."""
    return user_from_request(request, user_id)


CurrentUser = Annotated[str, Depends(current_user_id)]


def same_user(request: Request, user_id: str) -> str:
    """For the few routes with the person in the path (/users/{user_id}/...): it must be the signed-in person."""
    me = user_from_request(request, user_id)
    if me != user_id:
        raise HTTPException(status_code=403, detail="That is not your account")
    return user_id


OwnAccount = Annotated[str, Depends(same_user)]
