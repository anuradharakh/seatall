"""Curated events: nights out picked for your groups (docs/READINESS_PLAN.md C6).

For each of your groups (up to MAX_GROUPS, the ones you're talking in most recently first), the best MAX_EVENTS events of the next two weeks from the stored events
list: closest in meaning to what the group loves doing (onboarding's activity_interests, each matched on its own and events
nearest an outing nobody picked pushed down; the interests' names as one mood if that can't be done), then the ones most of the group is free for (counts only, never who). Someone in no group gets
events for their own interests, opened in their private SeatAll chat (decided 2026-11-02). Nothing is invented: no
events means an empty list; the events list down means "unavailable". The web types "@SeatAll let's go to …" into
the chat; the agent's choose_event does the rest.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import func, select

from app.db.models import Conversation, Group, GroupMember, Message, UserPreferences
from app.db.session import session_scope
from app.persistence import availability as availability_store
from app.persistence.messages import _uuid
from app.services import events_search
from app.services.clock import VENUE_TZ
from app.services.resolution import rank_activities

log = logging.getLogger(__name__)
MAX_GROUPS, MAX_EVENTS, POOL = 3, 3, 8


def _mood(lists: list) -> str:
    """What the people love doing, as the outing names ("Concert / Festival; Activity Venue; …"). Names, not each
    outing's long example list: that text sat about as close to a networking meetup as to a concert, so free work
    events won (evals/events, 2026-11-17: right event above the wrong one 40% -> 66%, wrong events in the top 3 for 6 -> 4
    of 10 groups)."""
    return "; ".join(a["name"] for a in rank_activities(lists)[:4])


def _fits(event: dict, fit: dict) -> dict:
    if fit["score"] is None:
        return {**event, "fits": None, "fit_score": None}
    text = f"{fit['free']} of {fit['of']} free" if fit["of"] else ""
    if fit["of_usual"]:
        text = (text + ", " if text else "") + f"{fit['fits_usual_times']} of {fit['of_usual']} fit their usual times"
    return {**event, "fits": text or None, "fit_score": fit["score"]}


def picks(member_ids: list[str], mood: str, embed=None, interests: list[str] | None = None) -> list[dict]:
    """The best events for these people: the search's best POOL by meaning (each of their `interests` matched on its
    own; `mood` if those can't be), then most of them free first."""
    found = events_search.search(mood=mood, interests=interests, limit=POOL, embed=embed)["events"]
    if not found or not member_ids:
        return found[:MAX_EVENTS]
    try:
        fits = availability_store.event_fits("", member_ids, VENUE_TZ, [
            {"start_at": datetime.fromisoformat(e["start_at"]),
             "end_at": datetime.fromisoformat(e["end_at"]) if e["end_at"] else None, "all_day": e.get("all_day")}
            for e in found])
    except Exception:
        log.warning("could not check the group's time for curated events", exc_info=True)
        return found[:MAX_EVENTS]
    scored = [_fits(e, f) for e, f in zip(found, fits)]
    order = sorted(range(len(scored)), key=lambda i: (-(scored[i]["fit_score"] or -1), i))   # stable: meaning breaks ties
    return [scored[i] for i in order[:MAX_EVENTS]]


def for_me(user_id: str, embed=None, first: str | None = None) -> dict:
    """{status, sections: [{kind: group|you, group_id, name, conversation_id, events}]}. `first`: a group of yours to put
    first (Home's "SeatAll noticed" group, so its card shows that group's events), even if it's quiet."""
    uid = _uuid(user_id)
    with session_scope() as s:
        last = (select(Message.conversation_id, func.max(Message.id).label("last")).group_by(Message.conversation_id)
                .subquery())
        # the groups you're talking in most recently first
        groups = s.execute(select(Group.id, Group.name, Conversation.id).join(GroupMember, GroupMember.group_id == Group.id)
                           .outerjoin(Conversation, (Conversation.group_id == Group.id) & (Conversation.kind == "group"))
                           .outerjoin(last, last.c.conversation_id == Conversation.id)
                           .where(GroupMember.user_id == uid, GroupMember.status == "active", Group.status == "active")
                           .order_by(*([(Group.id == _uuid(first)).desc()] if _uuid(first) else []),
                                     last.c.last.desc().nulls_last(), Group.name).limit(MAX_GROUPS)).all()
        wanted = []
        for gid, name, conv in groups:
            members = [str(m) for m in s.scalars(select(GroupMember.user_id).where(
                GroupMember.group_id == gid, GroupMember.status == "active"))]
            wanted.append({"kind": "group", "group_id": str(gid), "name": name,
                           "conversation_id": str(conv) if conv else None, "members": members})
        if not wanted:
            wanted = [{"kind": "you", "group_id": None, "name": None, "conversation_id": None, "members": [str(uid)]}]
        for w in wanted:
            lists = list(s.scalars(select(UserPreferences.activity_interests).where(
                UserPreferences.user_id.in_([_uuid(m) for m in w["members"]]))))
            w["mood"], w["interests"] = _mood(lists), [a["key"] for a in rank_activities(lists)]   # everything anyone picked
    try:
        with ThreadPoolExecutor(max_workers=len(wanted)) as pool:         # one embedding + search per group, at once
            found = list(pool.map(lambda w: picks(w["members"], w["mood"], embed, w["interests"]), wanted))
        sections = [{**{k: w[k] for k in ("kind", "group_id", "name", "conversation_id")}, "events": events}
                    for w, events in zip(wanted, found)]
    except events_search.EventsUnavailable:
        return {"status": "unavailable", "sections": []}
    return {"status": "ok", "sections": sections}
