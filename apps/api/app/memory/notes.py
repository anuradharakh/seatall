"""Notes and facts in the store: add (merging near-duplicates), recall for a plan, list, delete.

Privacy (MEMORY.md §6): a person's notes are only searched when they are accepted or
pending on the plan, and recall never says whose note it is — the group hears habits in
aggregate, not "Jen said…".
"""

import logging
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import PlanParticipant
from app.db.session import session_scope
from app.memory import signals
from app.memory import store as store_mod
from app.persistence.messages import _uuid
from app.persistence.plans import current_plan

log = logging.getLogger(__name__)

DUPLICATE_SCORE = float(os.getenv("SEATALL_NOTE_DUPLICATE_SCORE", "0.92"))   # at/above: same note, update it
MIN_RECALL_SCORE = float(os.getenv("SEATALL_RECALL_MIN_SCORE", "0.78"))      # below: not relevant (Vertex scores run high; calibrated live)
RECALL_CAP = 8
KINDS = ("preference", "habit", "venue", "norm")


def user_ns(user_id) -> tuple:
    return ("user", str(user_id), "notes")


def group_ns(group_id) -> tuple:
    return ("group", str(group_id), "facts")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_note(store, namespace: tuple, text: str, kind: str = "preference", source_plan_id: str | None = None,
             confidence: float = 0.7) -> tuple[str, bool]:
    """Save a note; a near-duplicate of an existing one updates it instead. Returns (key, created)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    hits = store.search(namespace, query=text, limit=1)
    if hits and (hits[0].score or 0) >= DUPLICATE_SCORE:
        item = hits[0]
        store.put(namespace, item.key, {**item.value, "text": text, "kind": kind, "last_used_at": _now(),
                                        "confidence": max(item.value.get("confidence", 0), confidence),
                                        "source_plan_id": source_plan_id or item.value.get("source_plan_id")})
        return item.key, False
    key = str(uuid.uuid4())
    store.put(namespace, key, {"text": text, "kind": kind, "source_plan_id": source_plan_id,
                               "confidence": confidence, "last_used_at": _now()})
    return key, True


def recall(store, namespaces: list[tuple], query: str, k: int = RECALL_CAP, min_score: float | None = None) -> list[dict]:
    """The best-matching notes across these namespaces (weak matches dropped), newest use recorded."""
    min_score = MIN_RECALL_SCORE if min_score is None else min_score
    found = []
    for ns in namespaces:
        found += [(hit, ns) for hit in store.search(ns, query=query, limit=k) if (hit.score or 0) >= min_score]
    found.sort(key=lambda pair: pair[0].score, reverse=True)
    out = []
    for hit, ns in found[:k]:
        store.put(ns, hit.key, {**hit.value, "last_used_at": _now()}, index=False)    # no re-embedding
        out.append({"text": hit.value["text"], "kind": hit.value.get("kind"), "scope": ns[0], "score": round(hit.score, 3)})
    return out


def recall_for_plan(thread_id: str, speaker_id: str, query: str = "", plan_id: str | None = None) -> dict:
    """What this chat's plan should remember: facts of its group + notes of people still in."""
    query = query.strip() or "dining preferences, habits and past outings"
    with session_scope() as s:
        plan = current_plan(s, thread_id, plan_id)
        people, group_id = [speaker_id], None
        if plan is not None:
            group_id = plan.group_id
            people = [str(u) for u in s.scalars(select(PlanParticipant.user_id).where(
                PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None),
                PlanParticipant.response_status.in_(("accepted", "pending"))))] or people
    # the group's notes and the speaker's own: notes about another person are theirs, and their text could name or
    # describe them ("someone in the plan" named the person in a two-person plan)
    namespaces = ([group_ns(group_id)] if group_id else []) + [user_ns(speaker_id)]
    try:
        notes = recall(store_mod.get_store(), namespaces, query)
    except Exception:
        log.exception("memory recall failed (thread=%s)", thread_id)
        return {"memories": [], "count": 0, "note": "Long-term memory is unavailable right now; plan without it."}
    memories = [{"text": n["text"], "kind": n["kind"], "about": "the group" if n["scope"] == "group" else "you"}
                for n in notes]
    out = {"memories": memories, "count": len(memories)}
    try:
        with session_scope() as s:
            leaning = signals.lean(s, [uuid.UUID(u) for u in people if _uuid(u)])
        if leaning and len(people) >= 4:
            # counts only in a group big enough that "2 of 3" doesn't point at someone
            out["people_lean"] = leaning       # e.g. {"signal": "likes:italian_restaurant", "people": 2, "of": 4}
    except Exception:
        log.exception("could not read learned signals (thread=%s)", thread_id)
    if group_id:
        try:
            from app.db.models import Group
            from app.services import rhythm
            with session_scope() as s:
                group = s.get(Group, group_id)
                r = rhythm.for_group(s, group) if group is not None else None
                went = rhythm.last_outings(s, group.id) if group is not None else []
            if r and (r["label"] or r["usually"] or went):
                # the group's habits from its past outings (2026-11-02): how often, what kind, when last, and where
                out["group_habits"] = {"meets": r["label"], "usually": [u["name"] for u in r["usually"]],
                                       "last_out_days_ago": r["days_since"], "last_places": went}
        except Exception:
            log.exception("could not read the group's habits (thread=%s)", thread_id)
    return out


def list_notes(store, user_id: str) -> list[dict]:
    return [{"key": i.key, "text": i.value["text"], "kind": i.value.get("kind"), "last_used_at": i.value.get("last_used_at")}
            for i in store.search(user_ns(user_id), limit=100)]


def delete_note(store, user_id: str, key: str) -> bool:
    if store.get(user_ns(user_id), key) is None:
        return False
    store.delete(user_ns(user_id), key)
    return True
