"""Who is this request from? The signed-in person (cookie session), or, only while login is being introduced, the old `user_id` URL parameter."""

import os

from fastapi import HTTPException, Query, Request

from app.security import sessions


def allow_user_id_param() -> bool:
    """The old way (a user id in the URL) works only outside production, and can be turned off with SEATALL_ALLOW_USER_ID_PARAM=false."""
    if sessions.is_prod():
        return False
    return os.getenv("SEATALL_ALLOW_USER_ID_PARAM", "true").lower() in ("1", "true", "yes")


def current_user_id(request: Request, user_id: str | None = Query(default=None)) -> str:
    """The cookie wins. Without one, a `user_id` parameter is accepted only while allow_user_id_param() is true."""
    person = sessions.user_for_token(request.cookies.get(sessions.COOKIE_NAME))
    if person:
        return person["id"]
    if user_id and allow_user_id_param():
        return user_id
    raise HTTPException(status_code=401, detail="Please sign in")
