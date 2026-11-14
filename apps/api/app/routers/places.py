"""Venue photos for the web app (UX refresh B3). `user_id` is a query parameter until real login lands (S12)."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse, Response

from app.data import directory
from app.services import place_photos
from app.security.current_user import CurrentUser, OwnAccount

router = APIRouter(prefix="/api/places", tags=["places"])

KEEP = "private, max-age=86400"       # the browser keeps a photo for a day: each miss costs two Places calls
NONE = "private, max-age=3600"        # and remembers "no photo" for an hour


@router.get("/photo")
def get_photo(place_id: str, user_id: CurrentUser, w: int = 600):
    """Redirect to the place's first photo; 404 (the app shows its placeholder) when there is none."""
    if user_id not in directory.USERS:
        raise HTTPException(status_code=403, detail="Unknown user")
    url = place_photos.photo_url(place_id, w)
    if url is None:
        return Response(status_code=404, headers={"Cache-Control": NONE})
    return RedirectResponse(url, status_code=302, headers={"Cache-Control": KEEP})
