"""Plan actions over HTTP. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from app.persistence import availability as availability_store
from app.persistence import plan_edits, plan_suggestions, rsvp, votes
from app.persistence.plan_chat import HTTP_STATUS, PlanActionError
from app.persistence.votes import VoteError

router = APIRouter(prefix="/api/plans", tags=["plans"])
_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422, "conflict": 409}


class NewVote(BaseModel):
    option_id: str


class NewRsvp(BaseModel):
    status: str   # pending | accepted | declined


class NewSuggestion(BaseModel):
    kind: str                                # time | venue | other
    proposed_start_at: str | None = None     # ISO 8601; no zone means the plan's own
    proposed_option_id: str | None = None
    note: str | None = None


class Reschedule(BaseModel):
    start_at: str
    end_at: str | None = None
    expected_version: int | None = None


class HandOff(BaseModel):
    new_organizer_id: str
    expected_version: int | None = None


class CancelPlan(BaseModel):
    with_booking: bool = False
    expected_version: int | None = None


class BookRequest(BaseModel):
    option_id: str
    date: str | None = None           # YYYY-MM-DD; defaults to the plan's day
    time: str | None = None           # "18:30" or "6:30pm"; defaults to the plan's time
    party_size: int | None = None     # defaults to the plan's party size
    phone: str | None = None          # defaults to the organizer's profile phone
    confirm: bool = False             # false: only preview what would be booked


class Slot(BaseModel):
    start_at: str
    end_at: str


class AvailabilityBody(BaseModel):
    slots: list[Slot]


class PlanDetails(BaseModel):
    changes: dict            # title, area_preference, party_size, budget_tier, vibes, occasion, time_flexibility, intent, category, subcategory
    expected_version: int | None = None


class Decision(BaseModel):
    expected_version: int | None = None


@router.post("/{plan_id}/votes")
def post_vote(plan_id: str, body: NewVote, user_id: str):
    try:
        return votes.cast_vote(plan_id, user_id, body.option_id)
    except VoteError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{plan_id}/rsvp")
def post_rsvp(plan_id: str, body: NewRsvp, user_id: str):
    try:
        return rsvp.set_rsvp(plan_id, user_id, body.status)
    except PlanActionError as exc:
        raise HTTPException(status_code=HTTP_STATUS[exc.kind], detail=exc.message)


def _act(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except PlanActionError as exc:
        raise HTTPException(status_code=HTTP_STATUS[exc.kind], detail=exc.message)


@router.post("/{plan_id}/suggestions")
def post_suggestion(plan_id: str, body: NewSuggestion, user_id: str):
    return _act(plan_suggestions.create, plan_id, user_id, body.kind, body.proposed_start_at, body.proposed_option_id, body.note)


@router.get("/{plan_id}/suggestions")
def get_suggestions(plan_id: str, user_id: str):
    return {"suggestions": _act(plan_suggestions.list_for, plan_id, user_id)}


@router.post("/{plan_id}/suggestions/{suggestion_id}/accept")
def accept_suggestion(plan_id: str, suggestion_id: str, user_id: str, body: Decision | None = None):
    return _act(plan_suggestions.resolve, plan_id, suggestion_id, user_id, True, body.expected_version if body else None)


@router.post("/{plan_id}/suggestions/{suggestion_id}/dismiss")
def dismiss_suggestion(plan_id: str, suggestion_id: str, user_id: str, body: Decision | None = None):
    return _act(plan_suggestions.resolve, plan_id, suggestion_id, user_id, False, body.expected_version if body else None)


@router.patch("/{plan_id}")
def patch_plan(plan_id: str, body: PlanDetails, user_id: str):
    """Edit the plan's details (organizer only). Send the version you last saw; a stale one gets 409."""
    return _act(plan_edits.update_details, plan_id, user_id, body.changes, body.expected_version)


@router.post("/{plan_id}/reschedule")
def post_reschedule(plan_id: str, body: Reschedule, user_id: str):
    return _act(plan_edits.reschedule, plan_id, user_id, body.start_at, body.end_at, body.expected_version)


@router.post("/{plan_id}/organizer")
def post_hand_off(plan_id: str, body: HandOff, user_id: str):
    return _act(plan_edits.hand_off, plan_id, user_id, body.new_organizer_id, body.expected_version)


@router.post("/{plan_id}/cancel-plan")
def post_cancel_plan(plan_id: str, body: CancelPlan, user_id: str):
    return _act(plan_edits.cancel_plan, plan_id, user_id, body.with_booking, body.expected_version)


@router.post("/{plan_id}/book")
def book_plan(plan_id: str, body: BookRequest, user_id: str):
    """Book a venue for the plan (organizer only), the way the Book button does it.

    Without `confirm` nothing is booked: the answer says exactly what would be (venue, day, time, party and
    any cancellation fee) as `needs_confirmation`, or why it cannot be booked (`missing`, or `alternatives`
    when the time is full). With `confirm: true` the person has seen that summary and clicked, which is
    their own confirmation (the chat's "say yes" gate is for the agent, not for a button)."""
    from zoneinfo import ZoneInfo
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.persistence.messages import _uuid
    from app.services import booking_flow

    pid = _uuid(plan_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan not found")
        thread, tz, start, party = plan.thread_id or "", plan.timezone, plan.start_at, plan.party_size
    local = start.astimezone(ZoneInfo(tz)) if start else None
    date = body.date or (local.date().isoformat() if local else None)
    time = body.time or (local.strftime("%H:%M") if local else None)

    def preview(plan_pk, summary, params):      # report instead of booking
        return {"needs_confirmation": True, "confirmation": {"summary": summary, "params": params}}

    result = booking_flow.book(thread, user_id, body.option_id, date, time, body.party_size or party, body.confirm,
                               body.confirm, body.phone, tz, plan_id, gate=(lambda *_: None) if body.confirm else preview)
    if result.get("reason") == "not_organizer":
        raise HTTPException(status_code=403, detail=result["message"])
    if result.get("reason") in ("no_plan", "unknown_option"):
        raise HTTPException(status_code=404, detail=result["message"])
    return result


def _booked_venue_spot(plan_id: str, user_id: str) -> tuple[float | None, float | None]:
    """Coordinates of the plan's confirmed venue, for a participant (404 / 403 otherwise)."""
    from sqlalchemy import select
    from app.db.models import Booking, Plan, PlanOption, PlanParticipant
    from app.db.session import session_scope
    from app.persistence.messages import _uuid

    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        if not pid or not s.get(Plan, pid):
            raise HTTPException(status_code=404, detail="Plan not found")
        if not (uid and s.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid))):
            raise HTTPException(status_code=403, detail="Not in this plan")
        option = s.scalar(select(PlanOption).join(Booking, Booking.option_id == PlanOption.id)
                          .where(Booking.plan_id == pid, Booking.status == "confirmed"))
        snap = option.snapshot if option else {}
        return snap.get("lat"), snap.get("lng")


@router.get("/{plan_id}/street-cams")
def get_street_cams(plan_id: str, user_id: str):
    """Public traffic camera snapshots near the booked venue (street context, not the dining room)."""
    from urllib.parse import quote
    from app.services import street_cams

    lat, lng = _booked_venue_spot(plan_id, user_id)
    cams = street_cams.cameras_near(lat, lng)
    return {"cameras": [{
        "label": c["label"], "distance_m": c["distance_m"], "age_min": c["age_min"],
        "image_path": f"/api/plans/{plan_id}/street-cams/image?user_id={user_id}&u={quote(c['snapshot'], safe='')}",
    } for c in cams]}


@router.get("/{plan_id}/street-cams/image")
def get_street_cam_image(plan_id: str, user_id: str, u: str):
    """One snapshot, fetched by the API so the browser never talks to the camera host."""
    from fastapi.responses import Response
    from app.services import street_cams

    _booked_venue_spot(plan_id, user_id)
    data = street_cams.fetch_image(u)
    if data is None:
        raise HTTPException(status_code=404, detail="Snapshot not available")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "max-age=60"})


def _option_in_plan(plan_id: str, user_id: str, option_id: str):
    """(name, address, snapshot) of one of the plan's options, for a participant (404 / 403 otherwise)."""
    from sqlalchemy import select
    from app.db.models import Plan, PlanOption, PlanParticipant
    from app.db.session import session_scope
    from app.persistence.messages import _uuid

    pid, uid, oid = _uuid(plan_id), _uuid(user_id), _uuid(option_id)
    with session_scope() as s:
        if not pid or not s.get(Plan, pid):
            raise HTTPException(status_code=404, detail="Plan not found")
        if not (uid and s.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid))):
            raise HTTPException(status_code=403, detail="Not in this plan")
        option = s.scalar(select(PlanOption).where(PlanOption.plan_id == pid, PlanOption.id == oid)) if oid else None
        if option is None:
            raise HTTPException(status_code=404, detail="Option not found")
        return option.name, option.area, dict(option.snapshot or {}), option.external_id


@router.get("/{plan_id}/options/{option_id}/gallery")
def get_option_gallery(plan_id: str, option_id: str, user_id: str):
    """Google photos and live street cameras for one option, for the place popup."""
    from urllib.parse import quote
    from app.services import place_photos, street_cams

    name, address, snap, external_id = _option_in_plan(plan_id, user_id, option_id)
    photos = place_photos.photo_refs(snap.get("place_id") or external_id)
    cams = street_cams.cameras_near(snap.get("lat"), snap.get("lng"))
    return {
        "name": name, "address": address, "maps_url": snap.get("maps_url"),
        "photos": [{"credit": p["credit"],
                    "image_path": f"/api/plans/{plan_id}/options/{option_id}/photo?user_id={user_id}&i={i}"}
                   for i, p in enumerate(photos)],
        "cameras": [{"label": c["label"], "distance_m": c["distance_m"], "age_min": c["age_min"],
                     "image_path": f"/api/plans/{plan_id}/street-cams/image?user_id={user_id}&u={quote(c['snapshot'], safe='')}"}
                    for c in cams],
    }


@router.get("/{plan_id}/options/{option_id}/photo")
def get_option_photo(plan_id: str, option_id: str, user_id: str, i: int = 0):
    """One Google photo of an option (by position), fetched by the API."""
    from fastapi.responses import Response
    from app.services import place_photos

    _, _, snap, external_id = _option_in_plan(plan_id, user_id, option_id)
    refs = place_photos.photo_refs(snap.get("place_id") or external_id)
    data = place_photos.photo_bytes(refs[i]["name"]) if 0 <= i < len(refs) else None
    if data is None:
        raise HTTPException(status_code=404, detail="Photo not available")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@router.put("/{plan_id}/availability")
def put_availability(plan_id: str, body: AvailabilityBody, user_id: str):
    """Replace the caller's free times for this plan (for people without a calendar, and guests)."""
    return _act(availability_store.set_slots, plan_id, user_id, [s.model_dump() for s in body.slots])


@router.get("/{plan_id}/availability")
def get_availability_for_plan(plan_id: str, user_id: str):
    """The caller's own free times plus the group-level answer (never anyone else's times)."""
    mine = _act(availability_store.my_slots, plan_id, user_id)
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.persistence.messages import _uuid
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        thread, plan_tz = plan.thread_id, plan.timezone
    return {"my_slots": mine, **_act(availability_store.for_plan, thread, [], plan_tz)}


@router.post("/{plan_id}/complete")
def complete_plan(plan_id: str, user_id: str, background: BackgroundTasks):
    """The organizer marks a booked plan as done; SeatAll then learns from it in the background."""
    from sqlalchemy import func
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.memory import consolidation
    from app.persistence.messages import _uuid

    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan not found")
        if uid is None or plan.organizer_id != uid:
            raise HTTPException(status_code=403, detail="Only the organizer can complete the plan")
        if plan.status != "booked":
            raise HTTPException(status_code=409, detail=f"A plan must be booked to complete it (it is {plan.status})")
        plan.status, plan.completed_at, plan.version = "completed", func.now(), plan.version + 1
    background.add_task(_consolidate, plan_id)
    return {"status": "completed", "learning": True}


def _consolidate(plan_id: str) -> None:
    from app.memory import consolidation
    try:
        consolidation.consolidate_plan(plan_id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("consolidation failed for plan %s", plan_id)
