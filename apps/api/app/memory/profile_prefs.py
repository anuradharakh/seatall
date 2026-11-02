"""Your own preferences, read and edited on the Profile and in onboarding (UX refresh B4, decision Q2/Q9).

Chat keeps its own path (preferences.record: union, permanent vs one-off, suggestions). Here the person edits the
whole answer themselves, so a field is replaced, not merged. The three states stay exact:

  value None, not declined   never answered (the agent may ask)
  []                          answered "none"
  in declined_fields          "prefer not to say" (the value is cleared; the agent doesn't ask)

Answering a declined field takes it out of declined_fields. Every change records `field_meta[field].source`
(profile | onboarding) and when. Only the person themselves can read or write these (user_id until S12).
"""

import re
import uuid
from datetime import datetime, timezone

from app.data import directory
from app.db.models import User, UserPreferences
from app.db.models.people import DIETARY_VALUES, PREFERRED_TIME_VALUES
from app.db.session import session_scope
from app.memory.preferences import PreferenceError, _clean
from app.registry import outings
from app.persistence.messages import _uuid

FIELDS = ("dietary", "cuisines_like", "cuisines_dislike", "vibes", "budget_tier", "home_area", "preferred_times",
          "activity_interests")
LISTS = ("dietary", "cuisines_like", "cuisines_dislike", "vibes", "preferred_times", "activity_interests")
SOURCES = ("profile", "onboarding")
MAX_ITEMS, MAX_TEXT = 20, 60


class ProfileError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def _value(field: str, raw):
    """Validate one answer into what the column stores. [] = "none" for the lists."""
    if field not in FIELDS:
        raise ProfileError("invalid", f"field must be one of: {', '.join(FIELDS)}")
    if field in LISTS:
        if not isinstance(raw, list):
            raise ProfileError("invalid", f"{field} must be a list ([] means none)")
        cap = len(outings.load()) if field == "activity_interests" else MAX_ITEMS
        if len(raw) > cap or any(len(str(v)) > MAX_TEXT for v in raw):
            raise ProfileError("invalid", f"{field}: at most {cap} items of {MAX_TEXT} characters")
        if not [v for v in raw if str(v).strip()]:
            return []
        if field == "activity_interests":       # what you love to do: the outing sheet's activity ids (UX v2 / B-V2)
            known = outings.load()
            bad = [v for v in raw if v not in known]
            if bad:
                raise ProfileError("invalid", f"Unknown activities: {', '.join(map(str, bad))}")
            return list(dict.fromkeys(raw))
        if field == "preferred_times":
            bad = [v for v in raw if v not in PREFERRED_TIME_VALUES]
            if bad:
                raise ProfileError("invalid", f"preferred_times must be from: {', '.join(PREFERRED_TIME_VALUES)}")
            return list(dict.fromkeys(raw))
        try:
            return _clean(field, raw)          # the chat path's vocabulary: dietary values, Title Case, lower-case vibes
        except PreferenceError as exc:
            raise ProfileError("invalid", str(exc))
    if field == "budget_tier":
        if not isinstance(raw, int) or isinstance(raw, bool) or not 1 <= raw <= 4:
            raise ProfileError("invalid", "budget_tier must be 1-4")
        return raw
    text = re.sub(r"\s+", " ", str(raw or "")).strip()     # home_area
    if not text or len(text) > MAX_TEXT:
        raise ProfileError("invalid", f"home_area must be 1-{MAX_TEXT} characters")
    return text


def _view(prefs: UserPreferences | None) -> dict:
    declined = set(prefs.declined_fields or []) if prefs else set()
    meta = (prefs.field_meta or {}) if prefs else {}
    out = {}
    for f in FIELDS:
        value = getattr(prefs, f) if prefs else None
        state = "declined" if f in declined else "unanswered" if value is None else "answered"
        out[f] = {"value": value, "state": state, "source": (meta.get(f) or {}).get("source"),
                  "updated_at": (meta.get(f) or {}).get("updated_at")}
    return out


def _me(session, user_id: str) -> uuid.UUID:
    uid = _uuid(user_id)
    if uid is None or session.get(User, uid) is None:
        raise ProfileError("not_found", "Unknown user")
    return uid


def read(user_id: str) -> dict:
    """Your preferences with their state, plus the fixed choices the sheets offer."""
    with session_scope() as s:
        uid = _me(s, user_id)
        return {"fields": _view(s.get(UserPreferences, uid)),
                "choices": {"dietary": DIETARY_VALUES, "preferred_times": PREFERRED_TIME_VALUES,
                            "activities": [{"key": k, "name": o.name, "category": o.category}
                                           for k, o in outings.load().items()]}}


def write(user_id: str, changes: dict, declined: list[str], source: str = "profile") -> dict:
    """Replace the given fields with your answers, and mark `declined` ones "prefer not to say". All or nothing."""
    if source not in SOURCES:
        raise ProfileError("invalid", f"source must be one of: {', '.join(SOURCES)}")
    declined = list(dict.fromkeys(declined or []))
    both = set(changes or {}) & set(declined)
    if both:
        raise ProfileError("invalid", f"{', '.join(sorted(both))}: answered and declined at once")
    clean = {f: _value(f, v) for f, v in (changes or {}).items()}
    for f in declined:
        if f not in FIELDS:
            raise ProfileError("invalid", f"field must be one of: {', '.join(FIELDS)}")
    with session_scope() as s:
        uid = _me(s, user_id)
        prefs = s.get(UserPreferences, uid)
        if prefs is None:
            prefs = UserPreferences(user_id=uid, declined_fields=[], field_meta={})
            s.add(prefs)
        def after(f):            # the field as it will be once saved
            return set() if f in declined else {v.lower() for v in (clean.get(f, getattr(prefs, f)) or [])}
        like, dislike = after("cuisines_like"), after("cuisines_dislike")
        if like & dislike:
            raise ProfileError("invalid", f"Can't both like and avoid: {', '.join(sorted(like & dislike)).title()}")
        now = datetime.now(timezone.utc).isoformat()
        meta = dict(prefs.field_meta or {})
        for f, v in clean.items():
            setattr(prefs, f, v)
            meta[f] = {"source": source, "updated_at": now}
        for f in declined:
            setattr(prefs, f, None)
            meta[f] = {"source": source, "updated_at": now}
        prefs.declined_fields = [f for f in (prefs.declined_fields or []) if f not in clean] + \
            [f for f in declined if f not in (prefs.declined_fields or [])]
        prefs.field_meta = meta
        s.flush()
        out = _view(prefs)
    directory.refresh()              # the agent reads profiles through the directory: show the change right away
    return {"fields": out}
