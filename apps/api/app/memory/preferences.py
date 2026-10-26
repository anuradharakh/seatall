"""Preferences stated in chat (MEMORY.md §4.2, team decision PR-04).

  permanent, about yourself  -> your profile now (field_meta.source = chat)
  one-off, about yourself    -> this plan only (plan_participants.plan_prefs)
  unclear, about yourself    -> a suggestion you accept or dismiss (memory_suggestions)
  about someone else         -> this plan only, marked stated_by_friend; never their profile

The speaker's id comes from the request config, never from the model, so nobody can
change another person's profile by naming them.
"""

import logging
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.data import directory
from app.db.models import MemorySuggestion, Plan, PlanParticipant, User, UserPreferences
from app.db.models.people import DIETARY_VALUES
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.persistence.plans import ensure_plan

log = logging.getLogger(__name__)

LIST_FIELDS = ("dietary", "cuisines_like", "cuisines_dislike", "vibes")
FIELDS = LIST_FIELDS + ("budget_tier",)
OPPOSITE = {"cuisines_like": "cuisines_dislike", "cuisines_dislike": "cuisines_like"}
RECORD_KEY = {"vibes": "vibe"}          # user_preferences column -> the key resolution.py uses


class PreferenceError(Exception):
    pass


def _clean(field: str, values: list) -> list | int:
    """Validate and normalize what the model heard into what the column stores."""
    if field not in FIELDS:
        raise PreferenceError(f"field must be one of: {', '.join(FIELDS)}")
    items = [str(v).strip() for v in (values or []) if str(v).strip()]
    if not items:
        raise PreferenceError("values is empty")
    if field == "budget_tier":
        raw = items[0]
        tier = len(raw) if set(raw) == {"$"} else int(raw) if raw.isdigit() else 0
        if not 1 <= tier <= 4:
            raise PreferenceError("budget_tier must be 1-4 (or $ to $$$$)")
        return tier
    if field == "dietary":
        norm = [re.sub(r"[\s-]+", "_", v.lower()) for v in items]
        bad = [v for v in norm if v not in DIETARY_VALUES]
        if bad:
            raise PreferenceError(f"dietary must be from: {', '.join(DIETARY_VALUES)} (got {', '.join(bad)})")
        return list(dict.fromkeys(norm))
    fmt = str.lower if field == "vibes" else str.title
    return list(dict.fromkeys(fmt(v) for v in items))


def _union(existing: list | None, new: list) -> list:
    seen = {x.lower() for x in existing or []}
    return list(existing or []) + [v for v in new if v.lower() not in seen]


def apply_to_profile(session, user_id: uuid.UUID, field: str, value, source: str) -> None:
    """Write one preference to the person's profile, recording where it came from."""
    prefs = session.get(UserPreferences, user_id)
    if prefs is None:
        prefs = UserPreferences(user_id=user_id, declined_fields=[], field_meta={})
        session.add(prefs)
    if field == "budget_tier":
        prefs.budget_tier = value
    else:
        setattr(prefs, field, _union(getattr(prefs, field), value))
        opposite = OPPOSITE.get(field)
        if opposite and getattr(prefs, opposite) is not None:
            drop = {v.lower() for v in value}
            setattr(prefs, opposite, [x for x in getattr(prefs, opposite) if x.lower() not in drop])
    prefs.field_meta = {**(prefs.field_meta or {}), field: {"source": source, "updated_at": datetime.now(timezone.utc).isoformat()}}
    if field in (prefs.declined_fields or []):          # they chose to share it now
        prefs.declined_fields = [f for f in prefs.declined_fields if f != field]
    session.flush()


def _find_participant(session, plan: Plan, name: str) -> PlanParticipant | None:
    wanted = re.sub(r"\W+", " ", name).strip().lower()
    hits = []
    for part in session.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None))):
        user = session.get(User, part.user_id)
        names = {user.display_name.lower(), user.full_name.lower(), user.full_name.split()[0].lower(), user.handle.lower()}
        if wanted in names:
            hits.append(part)
    if len(hits) > 1:
        raise PreferenceError(f"More than one '{name}' is in this plan — ask which one.")
    return hits[0] if hits else None


def _set_plan_prefs(part: PlanParticipant, field: str, value, source: str) -> None:
    prefs = dict(part.plan_prefs or {})
    prefs[field] = value if field == "budget_tier" else _union(prefs.get(field), value)
    part.plan_prefs, part.plan_prefs_source = prefs, source


def record(thread_id: str, speaker_id: str, kind: str, field: str, values: list, about: str | None = None,
           quote: str = "", plan_id: str | None = None, on_plan=None) -> dict:
    """Save one stated preference where the rules say it belongs; returns what happened."""
    speaker = _uuid(speaker_id)
    try:
        value = _clean(field, values)
        if kind not in ("permanent", "one_off", "unclear"):
            raise PreferenceError("kind must be permanent, one_off or unclear")
        with session_scope() as s:
            if speaker is None or s.get(User, speaker) is None:
                raise PreferenceError("Unknown speaker.")
            shown = value if isinstance(value, list) else [str(value)]

            if about:                                              # someone else: this plan only
                plan = ensure_plan(s, thread_id, speaker_id, None, plan_id)
                if plan is not None and on_plan:
                    on_plan(str(plan.id))
                part = _find_participant(s, plan, about) if plan else None
                if part is None:
                    return {"saved": False, "reason": "not_in_plan",
                            "message": f"{about} isn't in this plan. If they're not on SeatAll, pass what you heard "
                                       "in resolve_participants' guest_preferences instead."}
                if part.user_id == speaker:
                    about = None                                   # they named themselves; handled below
                elif part.plan_prefs_source == "self" and part.plan_prefs and field in part.plan_prefs:
                    # neutral: it used to tell the speaker that a named person had privately stated this
                    return {"saved": False, "reason": "kept_existing",
                            "message": "Not saved: this plan already has a preference set for that."}
                else:
                    _set_plan_prefs(part, field, value, "stated_by_friend")
                    return {"saved": True, "where": "this_plan_only", "field": field, "values": shown,
                            "message": f"Noted for this plan only: {about} — {field.replace('_', ' ')}: {', '.join(shown)}. "
                                       "Their profile is unchanged."}

            if kind == "permanent":
                apply_to_profile(s, speaker, field, value, "chat")
                where, message = "profile", f"Saved to your profile: {field.replace('_', ' ')} — {', '.join(shown)}."
            elif kind == "one_off":
                plan = ensure_plan(s, thread_id, speaker_id, None, plan_id)
                if plan is not None and on_plan:
                    on_plan(str(plan.id))
                part = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == speaker))
                _set_plan_prefs(part, field, value, "self")
                where, message = "this_plan_only", f"Noted for this plan only: {field.replace('_', ' ')} — {', '.join(shown)}."
            else:
                plan = ensure_plan(s, thread_id, speaker_id, None, plan_id)
                if plan is not None and on_plan:
                    on_plan(str(plan.id))
                s.add(MemorySuggestion(user_id=speaker, plan_id=plan.id if plan else None, field=field,
                                       value=", ".join(shown), quote=(quote or ", ".join(shown))[:500]))
                where, message = "suggestion", "I'll offer to save that to your profile — it's your call."
        if where == "profile":
            directory.refresh()
        return {"saved": True, "where": where, "field": field, "values": shown, "message": message}
    except PreferenceError as exc:
        return {"saved": False, "reason": "invalid", "message": str(exc)}


def plan_overrides(session, thread_id: str, plan_id: str | None = None) -> dict[str, dict]:
    """This plan's per-person preference overrides, keyed by user id, in resolution.py's key names."""
    from app.persistence.plans import current_plan
    plan = current_plan(session, thread_id, plan_id)
    if plan is None:
        return {}
    out = {}
    for part in session.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.plan_prefs.is_not(None))):
        if part.user_id and part.plan_prefs:
            out[str(part.user_id)] = {RECORD_KEY.get(f, f): v for f, v in part.plan_prefs.items()}
    return out
