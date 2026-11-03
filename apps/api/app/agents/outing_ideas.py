"""Ideas for an outing nobody has named yet (docs/READINESS_PLAN.md A1).

When the chat says "let's do something Saturday" (routing: unclear, or only a category) and SeatAll hasn't asked
what they'd like yet, the plan block gets one line:
what the people in this outing said they love doing in onboarding (`user_preferences.activity_interests`, counted,
never who), and what the group usually does (its past outings, `rhythm.usual_outings`). Once the outing is named
("find us dinner"), there is no line: a dinner plan is never pushed toward bowling. Never raises.
"""

import logging

from sqlalchemy import select

from app.db.models import Conversation, GroupMember, PlanParticipant, UserPreferences
from app.db.session import session_scope
from app.persistence.messages import _uuid, resolve_conversation
from app.registry import outings
from app.services import rhythm
from app.services.resolution import rank_activities

log = logging.getLogger(__name__)
MAX_IDEAS = 4


def _who(s, chat_id: str, plan_id: str | None, user_id: str) -> tuple[list, object]:
    """The people this outing is for (the plan's, not declined; else the group chat's members; else the speaker)
    and the chat's group id."""
    conv = resolve_conversation(s, chat_id, user_id)
    group_id = s.scalar(select(Conversation.group_id).where(Conversation.id == conv)) if conv else None
    pid = _uuid(plan_id) if plan_id else None
    people = list(s.scalars(select(PlanParticipant.user_id).where(
        PlanParticipant.plan_id == pid, PlanParticipant.user_id.is_not(None),
        PlanParticipant.response_status != "declined"))) if pid else []
    if not people and group_id:
        people = list(s.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group_id, GroupMember.status == "active")))
    if not people and _uuid(user_id):
        people = [_uuid(user_id)]
    return people, group_id


def _named(key: str) -> str:
    """The sheet's name with a few of its examples ("Activity Venue (e.g. bowling, mini golf, escape room)"), so the
    agent can offer something concrete."""
    o = outings.lookup(key)
    if o is None:
        return key
    examples = [e.strip() for e in str(o.facts.get("examples") or "").split(",") if e.strip()][:3]
    return f"{o.name} (e.g. {', '.join(examples)})" if examples else o.name


def line(chat_id: str, plan_id: str | None, user_id: str) -> str:
    """The plan block's ideas line, or '' when nobody said anything and the group has no past outings."""
    try:
        with session_scope() as s:
            people, group_id = _who(s, chat_id, plan_id, user_id)
            lists = list(s.scalars(select(UserPreferences.activity_interests).where(UserPreferences.user_id.in_(people)))) if people else []
            loved = rank_activities(lists)[:MAX_IDEAS]
            usually = rhythm.usual_outings(s, group_id) if group_id else []
    except Exception:
        log.warning("could not read outing ideas (chat=%s)", chat_id, exc_info=True)
        return ""
    parts = []
    if loved:
        parts.append("what they love doing (from their profiles): "
                     + " · ".join(f"{_named(a['key'])} {a['people']} of {len(people)}" for a in loved))
    if usually:
        parts.append("what this group usually does: " + " · ".join(_named(u["key"]) for u in usually))
    if not parts:
        return ""
    return ("Ideas, since no outing is named yet: " + "; ".join(parts) + ". Say them in everyday words (bowling, a "
            "concert), as ideas: never say it's what they want, and never say who loves what.")
