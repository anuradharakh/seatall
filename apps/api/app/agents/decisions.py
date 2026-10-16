"""Decision log: every choice the agent's code makes about a turn, saved so it can be measured later.

A "decision" is a deterministic or model call that routes or gates work: a trigger firing, a booking
guard refusing, a reply classifier labelling a message. Each one becomes an `activity_events` row with
`type = "agent_decision"` and a payload the eval phase reads:

    point, plan_id, conversation_id, user_id, input_summary, output, confidence, route, latency_ms, model

and, when LangSmith tracing is on, a run named `decision:<point>` tagged with the same ids.

Logging is best effort: a failure here is logged and swallowed, never raised into the agent's turn.
Keep `input_summary` short and free of private data (no preferences, emails or calendar details):
the group-visible facts the decision was made on, not the message history.
"""

import logging
import time
from contextlib import contextmanager
from typing import Iterator

from langsmith import traceable
from sqlalchemy import select

from app.db.models import ActivityEvent
from app.db.session import session_scope
from app.persistence.messages import _uuid

log = logging.getLogger(__name__)

EVENT_TYPE = "agent_decision"
MAX_SUMMARY_CHARS = 500


@traceable(run_type="chain", name="decision")
def _trace(payload: dict) -> dict:
    """The LangSmith side of a decision (a no-op when tracing is off)."""
    return payload


def log_decision(
    point: str,
    *,
    plan_id: str | None = None,
    conversation_id: str | None = None,
    user_id: str | None = None,
    input_summary: str = "",
    output=None,
    confidence: float | None = None,
    route: str | None = None,
    latency_ms: int | None = None,
    model: str | None = None,
) -> int | None:
    """Record one decision; returns the `activity_events.id` (None if it could not be saved)."""
    payload = {
        "point": point,
        "plan_id": str(plan_id) if plan_id else None,
        "conversation_id": str(conversation_id) if conversation_id else None,
        "user_id": str(user_id) if user_id else None,
        "input_summary": (input_summary or "")[:MAX_SUMMARY_CHARS],
        "output": output,
        "confidence": confidence,
        "route": route,
        "latency_ms": latency_ms,
        "model": model,
    }
    try:
        _trace(payload, langsmith_extra={
            "name": f"decision:{point}",
            "tags": [f"decision:{point}"] + ([f"route:{route}"] if route else []),
            "metadata": {k: payload[k] for k in ("plan_id", "conversation_id", "point", "route", "model")},
        })
    except Exception:
        log.warning("could not trace decision %s", point, exc_info=True)
    try:
        with session_scope() as s:
            row = ActivityEvent(plan_id=_uuid(plan_id), actor_type="agent", type=EVENT_TYPE, payload=payload)
            s.add(row)
            s.flush()
            return row.id
    except Exception:
        log.warning("could not save decision %s", point, exc_info=True)
        return None


@contextmanager
def timed() -> Iterator[dict]:
    """`with timed() as t: ...` then `t["ms"]` is the elapsed time, for `latency_ms`."""
    t, start = {"ms": None}, time.perf_counter()
    try:
        yield t
    finally:
        t["ms"] = int((time.perf_counter() - start) * 1000)


def decisions(
    *,
    plan_id: str | None = None,
    conversation_id: str | None = None,
    point: str | None = None,
    limit: int = 200,
) -> list[dict]:
    """Logged decisions, oldest first, filtered by plan, conversation and/or decision point."""
    q = select(ActivityEvent).where(ActivityEvent.type == EVENT_TYPE)
    if plan_id is not None:
        pid = _uuid(plan_id)
        if pid is None:
            return []
        q = q.where(ActivityEvent.plan_id == pid)
    if conversation_id is not None:
        q = q.where(ActivityEvent.payload["conversation_id"].astext == str(conversation_id))
    if point is not None:
        q = q.where(ActivityEvent.payload["point"].astext == point)
    with session_scope() as s:
        rows = s.scalars(q.order_by(ActivityEvent.id.desc()).limit(limit)).all()
        return [{"id": r.id, "created_at": r.created_at.isoformat(), **r.payload} for r in reversed(rows)]
