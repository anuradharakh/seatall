"""Sign in with an email and a password; a cookie keeps you signed in (S12)."""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app.security import sessions
from app.security.passwords import MAX_LENGTH

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str
    password: str


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(sessions.COOKIE_NAME, token, max_age=sessions.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=sessions.is_prod(), path="/")


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    if not body.email.strip() or not body.password or len(body.password) > MAX_LENGTH or len(body.email) > 320:
        raise HTTPException(status_code=401, detail="Email or password is wrong")
    result = sessions.login(body.email, body.password, request.headers.get("user-agent"))
    if result.ok:
        _set_cookie(response, result.token)
        return {"user": result.user}
    if result.reason == "locked":
        raise HTTPException(status_code=429, detail=f"Too many wrong passwords. Try again in {result.retry_minutes} minutes.")
    raise HTTPException(status_code=401, detail="Email or password is wrong")


@router.post("/logout")
def logout(request: Request, response: Response):
    sessions.logout(request.cookies.get(sessions.COOKIE_NAME))
    response.delete_cookie(sessions.COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    person = sessions.user_for_token(request.cookies.get(sessions.COOKIE_NAME))
    if not person:
        raise HTTPException(status_code=401, detail="Please sign in")
    return {"user": person}
