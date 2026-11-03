"""Why someone turned a place down, in their own words (docs/READINESS_PLAN.md A5).

"Avec is too far for me" -> the agent calls note_why_not with the reason as a short phrase ("too far"). There is no
fixed list of reasons: whatever they say is kept. So that the same meaning adds up ("too pricey", "too expensive"),
a new phrase is compared by meaning (embeddings) with the reasons already recorded and takes the closest one when it
is at least SAME_MEANING alike; otherwise it is kept as said. Measured on short reasons (2026-11-02): same meaning
0.89–0.96, different meanings at most 0.82. Without the embedding service the phrase is kept as said.

Kept in `activity_events` (type `option_turned_down`: the plan, the option, the reason; never the person's words),
and learned as `rejects:<reason>` in user_signals (app/memory/signals.py). Only the speaker's own reason is recorded.
"""

import logging
import math
import re
import uuid
from functools import lru_cache

from sqlalchemy import select

from app.db.models import ActivityEvent, PlanOption, PlanParticipant
from app.db.session import session_scope

log = logging.getLogger(__name__)
TYPE = "option_turned_down"
SAME_MEANING = 0.88
MAX_CHARS = 40
KNOWN = 200            # the most recent distinct reasons a new one is compared with


def tidy(phrase: str) -> str:
    """Lowercase, no surrounding punctuation, single spaces, at most MAX_CHARS."""
    text = re.sub(r"\s+", " ", str(phrase or "").strip().lower()).strip(" .,!?;:\"'")
    return text[:MAX_CHARS].strip()


@lru_cache(maxsize=512)
def _vector(phrase: str) -> tuple[float, ...] | None:
    try:
        from app.memory.store import vertex_embeddings
        return tuple(vertex_embeddings().embed_query(phrase))
    except Exception as exc:                                    # no login, offline, quota...
        log.warning("reason embedding unavailable (%s)", type(exc).__name__)
        return None


def _cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))
    return dot / norm if norm else 0.0


def same_as(phrase: str, known: list[str], vector=None) -> str:
    """The recorded reason that means the same as `phrase`, or `phrase` itself."""
    if phrase in known or not known:
        return phrase
    vector = vector or _vector
    mine = vector(phrase)
    if mine is None:
        return phrase
    best, score = phrase, SAME_MEANING
    for other in known:
        theirs = vector(other)
        if theirs is not None and (s := _cosine(mine, theirs)) >= score:
            best, score = other, s
    return best


def known_reasons(session) -> list[str]:
    rows = session.scalars(select(ActivityEvent.payload["reason"].astext).where(ActivityEvent.type == TYPE)
                           .order_by(ActivityEvent.id.desc()).limit(KNOWN * 3))
    return list(dict.fromkeys(r for r in rows if r))[:KNOWN]


def record(plan_id: str, option_id: str, user_id: str, reason: str, vector=None) -> dict:
    """Save why this person turned down one of this plan's options. Returns {done, reason} or {done: False, message}."""
    def _id(v):
        try:
            return uuid.UUID(str(v))
        except (TypeError, ValueError):
            return None
    pid, oid, uid = _id(plan_id), _id(option_id), _id(user_id)
    said = tidy(reason)
    if not said:
        return {"done": False, "message": "Say why in a few words (their reason, e.g. what they said)."}
    with session_scope() as s:
        option = s.get(PlanOption, oid) if oid else None
        me = s.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid)) if pid and uid else None
        if option is None or option.plan_id != pid or me is None:
            return {"done": False, "message": "That isn't one of the options of a plan they're in."}
        kept = same_as(said, known_reasons(s), vector)
        s.add(ActivityEvent(plan_id=pid, actor_type="user", actor_id=uid, type=TYPE,
                            payload={"option_id": str(oid), "reason": kept}))
        name = option.name
    try:
        from app.memory import signals
        signals.refresh(uid)
    except Exception:
        log.warning("could not refresh signals after a turn-down", exc_info=True)
    return {"done": True, "option": name, "reason": kept}
