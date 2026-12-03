"""The short clip made from a recap card's picture (Veo), started and finished in two steps so it works on Cloud Run, where nothing may
run after a reply is sent:

  start   `start_video` keeps a row (status 'making') and starts a Veo job, which answers at once with the job's name.
  check   `video_status` is what the screen asks every few seconds: while the row is 'making' it asks Veo whether the job is done and,
          when it is, keeps the clip as bytes (status 'ready') or the reason it failed (status 'failed').

Rules: only someone in the plan, only once the card exists (the clip animates the card's own picture, so the style and the friends
stay the same); one clip per card (a second ask returns it, so it is paid for once; only a failed one can be asked again); cartoon only,
no sound, no new people, no text. The whole feature can be switched off with SEATALL_RECAP_VIDEO=off. Models: SEATALL_RECAP_VIDEO_MODEL
(default veo-3.1-lite-generate-001, the lightest), SEATALL_RECAP_VIDEO_LOCATION (default us-central1), SEATALL_RECAP_VIDEO_SECONDS (4).
A clip that is still 'making' after STALE_MINUTES is marked failed, so a lost job never leaves the button spinning for ever.
"""

import functools
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.db.models import PlanRecap, PlanRecapVideo
from app.db.session import session_scope
from app.persistence.plan_chat import PlanActionError
from app.services.recap import RecapUnavailable, _plan_for

log = logging.getLogger(__name__)

VIDEO_MODEL = os.getenv("SEATALL_RECAP_VIDEO_MODEL", "veo-3.1-lite-generate-001")
VIDEO_LOCATION = os.getenv("SEATALL_RECAP_VIDEO_LOCATION", "us-central1")
SECONDS = int(os.getenv("SEATALL_RECAP_VIDEO_SECONDS", "4"))
STALE_MINUTES = 10

PROMPT = ("Gently animate this cartoon illustration: the friends laugh and raise their glasses, a soft candlelight flicker, a slow camera "
          "push-in. Keep the same cartoon style and the same characters. Do not add new people, text, letters or logos.")


def enabled() -> bool:
    return os.getenv("SEATALL_RECAP_VIDEO", "on").strip().lower() != "off"


@functools.lru_cache(maxsize=1)
def _client():
    """One client for the process, kept alive: a client made inline and dropped is closed by the garbage collector mid-request."""
    from google import genai
    return genai.Client(vertexai=True, project=os.environ["GCP_PROJECT_ID"], location=VIDEO_LOCATION)


def start_operation(image: bytes, mime: str) -> str:
    """Start a Veo job from the card's picture; returns the job's name. Answers at once, the clip comes later."""
    try:
        from google.genai import types
        op = _client().models.generate_videos(
            model=VIDEO_MODEL, prompt=PROMPT, image=types.Image(image_bytes=image, mime_type=mime),
            config=types.GenerateVideosConfig(aspect_ratio="16:9", duration_seconds=SECONDS, number_of_videos=1, generate_audio=False))
        return op.name
    except Exception as exc:
        raise RecapUnavailable(str(exc)[:200]) from exc


def poll_operation(name: str) -> tuple[str, bytes | None, str | None, str | None]:
    """Ask Veo about a job: ("making", None, None, None), ("done", bytes, mime, None) or ("failed", None, None, reason)."""
    try:
        from google.genai import types
        op = _client().operations.get(types.GenerateVideosOperation(name=name))
    except Exception as exc:
        log.warning("could not ask Veo about a clip yet: %s", str(exc)[:160])
        return "making", None, None, None                           # a hiccup: the next check asks again
    if not op.done:
        return "making", None, None, None
    if getattr(op, "error", None):
        return "failed", None, None, str(op.error)[:200]
    videos = (op.response.generated_videos if op.response else None) or []
    if not videos:
        reasons = getattr(op.response, "rai_media_filtered_reasons", None)
        return "failed", None, None, "the model made no clip" + (f" ({reasons})" if reasons else "")
    video = videos[0].video
    if not getattr(video, "video_bytes", None):
        return "failed", None, None, "the clip came back as a link, not as bytes"
    return "done", bytes(video.video_bytes), getattr(video, "mime_type", None) or "video/mp4", None


def _status(row: PlanRecapVideo | None, plan_id) -> dict:
    out = {"enabled": enabled(), "status": "none"}
    if row is not None:
        out.update(status=row.status, seconds=row.seconds)
        if row.status == "ready":
            out["url"] = f"/api/plans/{plan_id}/recap/video/file"
        if row.status == "failed":
            out["error"] = row.error or "SeatAll couldn't make the clip."
    return out


def _card(session, plan_id: str, user_id: str) -> tuple:
    plan = _plan_for(session, plan_id, user_id)
    recap = session.scalar(select(PlanRecap).where(PlanRecap.plan_id == plan.id))
    return plan, recap


def start_video(plan_id: str, user_id: str, *, start_fn=None) -> dict:
    """Ask for the clip: starts it if there is none (or the last try failed), else returns the one there is. No second spend."""
    if not enabled():
        raise PlanActionError("invalid", "The video is switched off.")
    with session_scope() as s:
        plan, recap = _card(s, plan_id, user_id)
        if recap is None:
            raise PlanActionError("invalid", "Make the card first: the clip animates its picture.")
        row = s.scalar(select(PlanRecapVideo).where(PlanRecapVideo.recap_id == recap.id))
        if row is not None and row.status != "failed":
            return _status(row, plan.id)
        if row is not None:
            s.delete(row)
            s.flush()
        image, mime, rid, pid = bytes(recap.image), recap.image_mime, recap.id, plan.id
        try:
            row = PlanRecapVideo(recap_id=recap.id, status="making", video_model=VIDEO_MODEL, seconds=SECONDS, requested_by=_uuid(user_id))
            s.add(row)
            s.flush()
        except IntegrityError:
            s.rollback()
            row = None
    if row is None:                                                  # two people asked at once: the first one started it
        with session_scope() as s:
            return _status(s.scalar(select(PlanRecapVideo).where(PlanRecapVideo.recap_id == rid)), pid)
    try:
        name = (start_fn or start_operation)(image, mime)
    except RecapUnavailable as exc:
        _finish(rid, "failed", error=str(exc))
        raise
    with session_scope() as s:
        s.execute(update(PlanRecapVideo).where(PlanRecapVideo.recap_id == rid).values(operation=name))
        return _status(s.scalar(select(PlanRecapVideo).where(PlanRecapVideo.recap_id == rid)), pid)


def _finish(recap_id, status: str, *, video=None, mime=None, error=None) -> None:
    """Close a 'making' row once; a second check that finds it already closed changes nothing."""
    with session_scope() as s:
        s.execute(update(PlanRecapVideo).where(PlanRecapVideo.recap_id == recap_id, PlanRecapVideo.status == "making")
                  .values(status=status, video=video, video_mime=mime, error=(error or None), operation=None,
                          finished_at=datetime.now(timezone.utc)))


def video_status(plan_id: str, user_id: str, *, poll_fn=None) -> dict:
    """Where the clip stands. While it is making, this asks Veo and keeps the clip the moment it is ready."""
    with session_scope() as s:
        plan, recap = _card(s, plan_id, user_id)
        row = s.scalar(select(PlanRecapVideo).where(PlanRecapVideo.recap_id == recap.id)) if recap is not None else None
        if row is None or row.status != "making":
            return _status(row, plan.id)
        rid, pid, op, created = recap.id, plan.id, row.operation, row.created_at
    if datetime.now(timezone.utc) - created > timedelta(minutes=STALE_MINUTES):
        _finish(rid, "failed", error="the clip took too long")
    elif op:                                                          # not yet started (the first call is still running): wait
        state, data, mime, error = (poll_fn or poll_operation)(op)
        if state == "done":
            _finish(rid, "ready", video=data, mime=mime)
        elif state == "failed":
            _finish(rid, "failed", error=error)
    with session_scope() as s:
        return _status(s.scalar(select(PlanRecapVideo).where(PlanRecapVideo.recap_id == rid)), pid)


def video_file(plan_id: str, user_id: str) -> tuple[bytes, str]:
    with session_scope() as s:
        plan, recap = _card(s, plan_id, user_id)
        row = s.scalar(select(PlanRecapVideo).where(PlanRecapVideo.recap_id == recap.id)) if recap is not None else None
        if row is None or row.status != "ready":
            raise PlanActionError("not_found", "This card has no clip yet.")
        return bytes(row.video), row.video_mime or "video/mp4"


def _uuid(value):
    from app.persistence.messages import _uuid as u
    return u(value)
