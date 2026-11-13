"""Mood boards (UX refresh B5): your saved moods, private to you.

A mood is the pictures you picked (keys of the app's built-in inspiration pictures, not URLs), their vibes in our
words and a few words of context. It never searches by itself: the app turns it into a request you send to SeatAll,
so the agent, Jev routing and our ranking do the finding. Someone else's mood is "not found", never "forbidden".
"""

import re
import uuid

from sqlalchemy import func, select

from app.db.models import Mood, User
from app.db.session import session_scope
from app.persistence.messages import _uuid

MAX_MOODS, MAX_PICTURES, MAX_VIBES = 50, 12, 5
PICTURE_KEY = re.compile(r"^[a-z0-9-]{1,40}$")


class MoodError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def _view(m: Mood) -> dict:
    return {"id": str(m.id), "title": m.title, "pictures": list(m.pictures), "vibes": list(m.vibes),
            "context": m.context, "created_at": m.created_at.isoformat()}


def _me(session, user_id: str) -> uuid.UUID:
    uid = _uuid(user_id)
    if uid is None or session.get(User, uid) is None:
        raise MoodError("not_found", "Unknown user")
    return uid


def list_mine(user_id: str) -> list[dict]:
    with session_scope() as s:
        uid = _me(s, user_id)
        return [_view(m) for m in s.scalars(select(Mood).where(Mood.user_id == uid).order_by(Mood.created_at.desc()))]


def _clean(title: str, pictures: list[str], vibes: list[str], context: str | None) -> tuple[str, list[str], list[str], str | None]:
    """The checks a mood must pass to be saved or changed, and its tidied values."""
    title = re.sub(r"\s+", " ", title or "").strip()
    if not 1 <= len(title) <= 60:
        raise MoodError("invalid", "A mood needs a title of 1-60 characters")
    pictures = list(dict.fromkeys(pictures or []))
    if not 1 <= len(pictures) <= MAX_PICTURES or not all(isinstance(p, str) and PICTURE_KEY.match(p) for p in pictures):
        raise MoodError("invalid", f"Pick 1-{MAX_PICTURES} pictures")
    vibes = list(dict.fromkeys(str(v).strip().lower() for v in (vibes or []) if str(v).strip()))
    if len(vibes) > MAX_VIBES or any(len(v) > 30 for v in vibes):
        raise MoodError("invalid", f"Up to {MAX_VIBES} vibes of 30 characters")
    context = re.sub(r"\s+", " ", context or "").strip() or None
    if context and len(context) > 200:
        raise MoodError("invalid", "Keep the context to 200 characters")
    return title, pictures, vibes, context


def create(user_id: str, title: str, pictures: list[str], vibes: list[str], context: str | None = None) -> dict:
    title, pictures, vibes, context = _clean(title, pictures, vibes, context)
    with session_scope() as s:
        uid = _me(s, user_id)
        if s.scalar(select(func.count()).select_from(Mood).where(Mood.user_id == uid)) >= MAX_MOODS:
            raise MoodError("invalid", f"You can keep up to {MAX_MOODS} moods: delete one first")
        mood = Mood(user_id=uid, title=title, pictures=pictures, vibes=vibes, context=context)
        s.add(mood)
        s.flush()
        s.refresh(mood)
        return _view(mood)


def update(user_id: str, mood_id: str, title: str, pictures: list[str], vibes: list[str], context: str | None = None) -> dict:
    """Rename a mood or change its pictures: everything but the owner and the date is replaced (same checks as a new one)."""
    title, pictures, vibes, context = _clean(title, pictures, vibes, context)
    with session_scope() as s:
        uid = _me(s, user_id)
        mood = s.get(Mood, _uuid(mood_id)) if _uuid(mood_id) else None
        if mood is None or mood.user_id != uid:
            raise MoodError("not_found", "Mood not found")
        mood.title, mood.pictures, mood.vibes, mood.context = title, pictures, vibes, context
        s.flush()
        s.refresh(mood)
        return _view(mood)


def delete(user_id: str, mood_id: str) -> None:
    with session_scope() as s:
        uid = _me(s, user_id)
        mood = s.get(Mood, _uuid(mood_id)) if _uuid(mood_id) else None
        if mood is None or mood.user_id != uid:
            raise MoodError("not_found", "Mood not found")
        s.delete(mood)


def agent_note(user_id: str, mood_id: str | None) -> str | None:
    """What the agent is told, behind the scenes, when someone sends a request that came from their mood: the words
    they typed with it. Only their own mood (never raises: a missing, someone else's or wordless mood is no note).
    The note is never posted in a chat."""
    if not mood_id:
        return None
    try:
        with session_scope() as s:
            uid, mid = _uuid(user_id), _uuid(mood_id)
            mood = s.get(Mood, mid) if mid else None
            if uid is None or mood is None or mood.user_id != uid or not (mood.context or "").strip():
                return None
            return mood.context.strip()
    except Exception:
        return None


def with_note(text: str, note: str | None) -> str:
    """The message the agent gets: their words plus the note, which it uses to choose places and does not repeat."""
    if not note:
        return text
    return (f'{text}\n\n(Context from their saved mood, not said in the chat: "{note}". Use it to choose places; '
            f"don't quote it back.)")
