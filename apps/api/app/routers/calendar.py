"""Google Calendar connection endpoints. `user_id` is a query/path parameter until real login (S12)."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.persistence import calendar
from app.persistence.calendar import CalendarError
from app.security import oauth_state
from app.security.oauth_state import StateError
from app.services import google_calendar
from app.services.user_db import get_user_profile
from app.security.current_user import CurrentUser, OwnAccount

router = APIRouter(tags=["calendar"])
_STATUS = {"not_found": 404, "invalid": 422, "expired": 409}


def _callback_html(message: str, ok: bool = True) -> str:
    color = "#2F7A4D" if ok else "#B33405"
    return f"""<!doctype html><html><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>SeatAll · Calendar</title></head>
<body style="font-family:-apple-system,system-ui,sans-serif;background:#FAF3EA;color:#241F1B;
display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center">
<div style="max-width:340px;padding:24px">
<div style="font-size:42px;margin-bottom:8px">{'✅' if ok else '⚠️'}</div>
<h2 style="color:{color};margin:0 0 8px">{'Calendar connected' if ok else 'Not connected'}</h2>
<p style="color:#7A6D63;line-height:1.5">{message}</p>
</div>
<script>setTimeout(function(){{window.close();}},2500);</script>
</body></html>"""


def _calendar_call(fn, *args):
    try:
        return fn(*args)
    except CalendarError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.get("/calendar/google/connect")
def calendar_connect(user_id: CurrentUser):
    """Return the Google consent URL for this user to start the OAuth flow."""
    if not google_calendar.is_configured():
        return {
            "configured": False,
            "auth_url": None,
            "error": "Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in apps/api/.env",
        }
    login_hint = (get_user_profile(user_id) or {}).get("email")
    return {
        "configured": True,
        "auth_url": google_calendar.build_auth_url(state=oauth_state.issue(user_id), login_hint=login_hint),
    }


@router.get("/calendar/google/callback")
def calendar_callback(code: str = None, state: str = None, error: str = None):
    """OAuth redirect target: exchange the code and store the (encrypted) connection for the user."""
    if error or not code or not state:
        return HTMLResponse(_callback_html("Connection was cancelled.", ok=False))
    try:
        user_id = oauth_state.verify(state)          # the user comes ONLY from a state we signed; nothing is exchanged otherwise
    except StateError as exc:
        return HTMLResponse(_callback_html(str(exc), ok=False))
    try:
        tok = google_calendar.exchange_code(code)
        info = calendar.save_connection(user_id, tok)
        return HTMLResponse(_callback_html(f"Connected {info['email']}. You can close this tab and return to SeatAll."))
    except CalendarError as exc:
        return HTMLResponse(_callback_html(f"Couldn't connect: {exc.message}", ok=False))
    except google_calendar.ScopeNotGranted as exc:
        return HTMLResponse(_callback_html(str(exc), ok=False))
    except Exception:
        return HTMLResponse(_callback_html("Couldn't connect to Google. Please try again.", ok=False))


@router.get("/users/{user_id}/calendar/status")
def calendar_status(user_id: OwnAccount):
    return calendar.status(user_id)


@router.post("/users/{user_id}/calendar/disconnect")
def calendar_disconnect(user_id: OwnAccount):
    calendar.disconnect(user_id)
    return {"connected": False}


class SelectedCalendars(BaseModel):
    calendar_ids: list[str]


@router.get("/api/me/calendars")
def get_calendars(user_id: CurrentUser):
    """The person's Google calendars and which ones count toward availability."""
    return {"calendars": _calendar_call(calendar.calendars, user_id)}


@router.put("/api/me/calendars")
def put_calendars(body: SelectedCalendars, user_id: CurrentUser):
    return {"selected_calendar_ids": _calendar_call(calendar.set_selected, user_id, body.calendar_ids)}
