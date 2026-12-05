"""Plan actions over HTTP. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel

from app.persistence import availability as availability_store
from app.persistence import plan_edits, plan_suggestions, rsvp, votes
from app.persistence import plans as plan_store
from app.persistence.plan_chat import HTTP_STATUS, PlanActionError
from app.persistence.votes import VoteError
from app.security.current_user import CurrentUser, OwnAccount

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
def post_vote(plan_id: str, body: NewVote, user_id: CurrentUser):
    try:
        return votes.cast_vote(plan_id, user_id, body.option_id)
    except VoteError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{plan_id}/remind-votes")
def post_remind_votes(plan_id: str, user_id: CurrentUser):
    """The organizer's "Remind to vote": an alert to everyone who hasn't voted, once an hour at most."""
    try:
        return votes.remind_to_vote(plan_id, user_id)
    except VoteError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.post("/{plan_id}/again")
def post_again(plan_id: str, user_id: CurrentUser):
    """A past plan's "Plan it again": SeatAll's line with what the plan was, in the group chat or for your private
    chat. Nothing is booked or created (app/chat/again.py)."""
    from app.chat import again
    return _act(again.offer_again, plan_id, user_id)


@router.post("/{plan_id}/recap")
def post_recap(plan_id: str, user_id: CurrentUser):
    """The funny recap card for a past plan (app/services/recap.py): made once, then the saved one is returned."""
    from app.services import recap
    try:
        return _act(recap.make_recap, plan_id, user_id)
    except recap.RecapUnavailable:
        raise HTTPException(status_code=503, detail="SeatAll couldn't draw the recap right now. Try again in a minute.")


@router.get("/{plan_id}/recap")
def get_plan_recap(plan_id: str, user_id: CurrentUser):
    from app.services import recap
    return _act(recap.get_recap, plan_id, user_id)


@router.get("/{plan_id}/recap/image")
def get_plan_recap_image(plan_id: str, user_id: CurrentUser):
    from app.services import recap
    data, mime = _act(recap.recap_image, plan_id, user_id)
    return Response(content=data, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})


class PickStyle(BaseModel):
    characters: str    # neutral | original


@router.post("/{plan_id}/recap/compare")
def post_recap_compare(plan_id: str, user_id: CurrentUser):
    """Draw the card both ways (neutral, original) to pick from. Two pictures, so it costs two; asking again returns the same two."""
    from app.services import recap
    try:
        return _act(recap.draw_candidates, plan_id, user_id)
    except recap.RecapUnavailable:
        raise HTTPException(status_code=503, detail="SeatAll couldn't draw the pictures right now. Try again in a minute.")


@router.get("/{plan_id}/recap/candidates")
def get_recap_candidates(plan_id: str, user_id: CurrentUser):
    from app.services import recap
    return _act(recap.get_candidates, plan_id, user_id)


@router.get("/{plan_id}/recap/candidates/{characters}/image")
def get_recap_candidate_image(plan_id: str, characters: str, user_id: CurrentUser):
    from app.services import recap
    data, mime = _act(recap.candidate_image, plan_id, user_id, characters)
    return Response(content=data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{plan_id}/recap/pick")
def post_recap_pick(plan_id: str, body: PickStyle, user_id: CurrentUser):
    """Keep one of the two drawn pictures as the plan's card."""
    from app.services import recap
    return _act(recap.pick_candidate, plan_id, user_id, body.characters)


@router.get("/{plan_id}/recap/video")
def get_recap_video(plan_id: str, user_id: CurrentUser):
    """Where the card's clip stands (none, making, ready, failed); while it is making, this also asks Veo and keeps the clip when done."""
    from app.services import recap_video
    return _act(recap_video.video_status, plan_id, user_id)


@router.post("/{plan_id}/recap/video")
def post_recap_video(plan_id: str, user_id: CurrentUser):
    """Start the clip made from the card's picture (once per card). It takes about a minute: the screen asks the GET above until ready."""
    from app.services import recap, recap_video
    try:
        return _act(recap_video.start_video, plan_id, user_id)
    except recap.RecapUnavailable:
        raise HTTPException(status_code=503, detail="SeatAll couldn't start the clip right now. Try again in a minute.")


@router.get("/{plan_id}/recap/video/file")
def get_recap_video_file(plan_id: str, user_id: CurrentUser, request: Request):
    """The clip itself. Browsers ask for it in pieces (Range), so a video can start playing and be skipped through."""
    from app.services import recap_video
    data, mime = _act(recap_video.video_file, plan_id, user_id)
    headers = {"Cache-Control": "private, max-age=86400", "Accept-Ranges": "bytes"}
    spec = (request.headers.get("range") or "").strip()
    if spec.startswith("bytes="):
        try:
            first, _, last = spec[6:].split(",")[0].partition("-")
            start = int(first) if first else max(0, len(data) - int(last))
            end = min(int(last), len(data) - 1) if first and last else len(data) - 1
            if start > end or start >= len(data):
                raise ValueError
        except ValueError:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{len(data)}"})
        return Response(content=data[start:end + 1], status_code=206, media_type=mime,
                        headers={**headers, "Content-Range": f"bytes {start}-{end}/{len(data)}"})
    return Response(content=data, media_type=mime, headers=headers)


@router.post("/{plan_id}/rsvp")
def post_rsvp(plan_id: str, body: NewRsvp, user_id: CurrentUser):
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
def post_suggestion(plan_id: str, body: NewSuggestion, user_id: CurrentUser):
    return _act(plan_suggestions.create, plan_id, user_id, body.kind, body.proposed_start_at, body.proposed_option_id, body.note)


@router.get("/{plan_id}/calendar.ics")
def calendar_file(plan_id: str, user_id: CurrentUser):
    """The booked plan as an .ics file (Apple Calendar, Outlook): for people who add it themselves."""
    from app.services import calendar_links
    status, view = plan_store.get_plan_view(plan_id, user_id)
    if status != "ok":
        raise HTTPException(status_code=_STATUS[status], detail="Plan not found" if status == "not_found" else "Not a participant of this plan")
    ev = calendar_links.event(view)
    if not ev:
        raise HTTPException(status_code=404, detail="This plan has no upcoming booking to add")
    return Response(calendar_links.ics(ev), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="seatall-plan.ics"'})


@router.get("/{plan_id}/suggestions")
def get_suggestions(plan_id: str, user_id: CurrentUser):
    return {"suggestions": _act(plan_suggestions.list_for, plan_id, user_id)}


@router.post("/{plan_id}/suggestions/{suggestion_id}/accept")
def accept_suggestion(plan_id: str, suggestion_id: str, user_id: CurrentUser, body: Decision | None = None):
    return _act(plan_suggestions.resolve, plan_id, suggestion_id, user_id, True, body.expected_version if body else None)


@router.post("/{plan_id}/suggestions/{suggestion_id}/dismiss")
def dismiss_suggestion(plan_id: str, suggestion_id: str, user_id: CurrentUser, body: Decision | None = None):
    return _act(plan_suggestions.resolve, plan_id, suggestion_id, user_id, False, body.expected_version if body else None)


@router.post("/{plan_id}/budget/{direction}")
def step_budget(plan_id: str, direction: str, user_id: CurrentUser):
    """One budget step cheaper or pricier for this plan (the chat's "Cheaper option" button). Anyone in the plan."""
    return _act(plan_edits.step_budget, plan_id, user_id, direction)


@router.post("/{plan_id}/area/near-me")
def area_near_me(plan_id: str, user_id: CurrentUser):
    """The plan's area becomes the caller's home area (the chat's "Closer to me" button). Anyone in the plan."""
    return _act(plan_edits.area_near_me, plan_id, user_id)


@router.patch("/{plan_id}")
def patch_plan(plan_id: str, body: PlanDetails, user_id: CurrentUser):
    """Edit the plan's details (organizer only). Send the version you last saw; a stale one gets 409."""
    return _act(plan_edits.update_details, plan_id, user_id, body.changes, body.expected_version)


@router.post("/{plan_id}/reschedule")
def post_reschedule(plan_id: str, body: Reschedule, user_id: CurrentUser):
    return _act(plan_edits.reschedule, plan_id, user_id, body.start_at, body.end_at, body.expected_version)


@router.post("/{plan_id}/organizer")
def post_hand_off(plan_id: str, body: HandOff, user_id: CurrentUser):
    return _act(plan_edits.hand_off, plan_id, user_id, body.new_organizer_id, body.expected_version)


@router.post("/{plan_id}/cancel-plan")
def post_cancel_plan(plan_id: str, body: CancelPlan, user_id: CurrentUser):
    return _act(plan_edits.cancel_plan, plan_id, user_id, body.with_booking, body.expected_version)


@router.post("/{plan_id}/book")
def book_plan(plan_id: str, body: BookRequest, user_id: CurrentUser):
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


@router.put("/{plan_id}/availability")
def put_availability(plan_id: str, body: AvailabilityBody, user_id: CurrentUser):
    """Replace the caller's free times for this plan (for people without a calendar, and guests)."""
    return _act(availability_store.set_slots, plan_id, user_id, [s.model_dump() for s in body.slots])


@router.get("/{plan_id}/availability")
def get_availability_for_plan(plan_id: str, user_id: CurrentUser):
    """The caller's own free times plus the group-level answer (never anyone else's times)."""
    mine = _act(availability_store.my_slots, plan_id, user_id)
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.persistence.messages import _uuid
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        thread, plan_tz = plan.thread_id, plan.timezone
    return {"my_slots": mine, **_act(availability_store.for_plan, thread, [], plan_tz)}


@router.get("/{plan_id}/free-times")
def get_free_times(plan_id: str, user_id: CurrentUser, days: int = 14):
    """How many of the plan's people are free at each usual start time over the next `days` (counts only)."""
    return _act(availability_store.free_times, plan_id, user_id, days)


@router.get("/{plan_id}/nearby")
def get_nearby(plan_id: str, user_id: CurrentUser):
    """Nearby places with a table for the plan's day, time and party (C14): looked up, nothing saved."""
    from app.services import nearby
    return _act(nearby.find, plan_id, user_id)


@router.post("/{plan_id}/nearby/{place_id}")
def pick_nearby(plan_id: str, place_id: str, user_id: CurrentUser):
    """Add a nearby place to the plan; a guest's pick is suggested to the organizer too."""
    from app.services import nearby
    return _act(nearby.pick, plan_id, user_id, place_id)


@router.post("/{plan_id}/complete")
def complete_plan(plan_id: str, user_id: CurrentUser, background: BackgroundTasks):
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
