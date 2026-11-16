"""SeatAll offers, once, to start a plan when friends agree on an outing without tagging it (docs/READINESS_PLAN.md A4,
decided by Beste 2026-11-02).

"let's go bowling saturday!" in a group chat: the speak gate says it isn't a request to SeatAll, so nothing happens.
Now, when also
  - it's a group chat (a plan chat already has its plan) and nothing is being planned for the group,
  - Jev says the friends are proposing or agreeing to go out together (OFFER_THRESHOLD, 0.7), and
  - SeatAll hasn't offered in this chat for a week (COOLDOWN),
SeatAll posts one line: "Want me to start a plan for bowling on Saturday? Just say yes." The idea is the friends' own,
shortened by one small model call (at most 6 words; "that" when it fails). Nothing is created. Within WINDOW, anyone in
the chat who says yes (the booking yes check: rules, then Jev) starts it: the agent runs for them with the idea, and
they organize. A no, silence or other talk: nothing. Offers and accepts are kept in activity_events
(`plan_offered`, `plan_offer_accepted`) and the decision log. Switch off with SEATALL_OFFER=off. Never raises.
"""

import logging
import os
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agents import decisions
from app.db.models import ActivityEvent, Conversation
from app.db.session import session_scope
from app.persistence.messages import _uuid

log = logging.getLogger(__name__)

QUESTION = ("Friends are talking in their group chat. Is this message proposing or agreeing that they go out or do "
            "something together (an outing, an activity, a meal, an event), so that a plan could be started? Small talk, "
            "opinions about something else, or questions about a plan they already have are not.")
OFFERED, ACCEPTED = "plan_offered", "plan_offer_accepted"
COOLDOWN = timedelta(days=7)
WINDOW = timedelta(minutes=30)
MAX_IDEA_WORDS = 6


def threshold() -> float:
    return float(os.getenv("SEATALL_OFFER_THRESHOLD", "0.7"))


def enabled() -> bool:
    return os.getenv("SEATALL_OFFER", "on").lower() != "off"


def _group_of(s, conversation_id: str):
    conv = s.get(Conversation, _uuid(conversation_id)) if _uuid(conversation_id) else None
    return conv.group_id if conv is not None and conv.kind == "group" else None


def _last_offer(s, conversation_id: str):
    return s.scalar(select(ActivityEvent).where(ActivityEvent.type == OFFERED,
                                                ActivityEvent.payload["conversation_id"].astext == str(conversation_id))
                    .order_by(ActivityEvent.id.desc()).limit(1))


def short_idea(text: str, recent: list[str], llm=None) -> str:
    """The friends' idea in at most MAX_IDEA_WORDS words ("bowling on Saturday"), or "that"."""
    try:
        from app.agents.orchestrator import _build_llm
        model = llm or _build_llm()
        prompt = ("Friends in a group chat are making plans. In at most 6 words, what outing are they proposing, and when "
                  "if they said? Reply with only those words, lowercase, no punctuation (e.g. \"bowling on saturday\", "
                  "\"dinner friday night\").\n\nRecent chat:\n" + "\n".join(recent[-4:]) + f"\nLatest: {text}")
        out = model.invoke(prompt)
        from app.agents.model import text_of
        words = re.sub(r"[^\w\s'&-]", "", text_of(out)).split()
        return " ".join(words[:MAX_IDEA_WORDS]) or "that"
    except Exception:
        log.warning("could not shorten the idea; offering for 'that'", exc_info=True)
        return "that"


def maybe_offer(conversation_id: str, user_id: str, message_id: int | None, text: str, backend=None, idea=None,
                now: datetime | None = None) -> bool:
    """After the speak gate said no: offer to start a plan if the friends are agreeing on an outing. True if offered."""
    if not enabled():
        return False
    now = now or datetime.now(timezone.utc)
    try:
        from app.chat import gate
        from app.services import rhythm
        with session_scope() as s:
            group_id = _group_of(s, conversation_id)
            if group_id is None or rhythm.group_has_open_plan(s, group_id):
                return False
            last = _last_offer(s, conversation_id)
            if last is not None and now - last.created_at < COOLDOWN:
                return False
        jev = backend or gate._jev()
        if jev is None or gate.is_chatter(text):
            return False
        context = gate._context(conversation_id, message_id)
        with decisions.timed() as t:
            p, model = jev.noul({"message": text[:gate.MAX_CHARS], **context}, QUESTION)
        offer = p >= threshold()
        decisions.log_decision("offer", conversation_id=conversation_id, user_id=user_id, input_summary=text,
                               output={"offer": offer, "threshold": threshold()}, confidence=round(p, 3),
                               route="offer" if offer else "skip", latency_ms=t["ms"], model=model)
        if not offer:
            return False
        what = (idea or short_idea)(text, context["recent_chat"])
        line = f"Want me to start a plan for {what}? Just say yes."
        from app.persistence.messages import save_message
        posted = save_message(conversation_id, user_id, line, sender_type="agent")
        with session_scope() as s:
            s.add(ActivityEvent(group_id=group_id, actor_type="agent", type=OFFERED,
                                payload={"conversation_id": str(conversation_id), "message_id": posted, "idea": what,
                                         "from_message": message_id, "text": line}))
        return True
    except Exception:
        log.warning("plan offer failed (conversation=%s)", conversation_id, exc_info=True)
        return False


def pending(conversation_id: str, now: datetime | None = None) -> dict | None:
    """The offer still waiting for a yes in this chat (posted within WINDOW, not taken, nothing planned since), or None."""
    now = now or datetime.now(timezone.utc)
    try:
        from app.services import rhythm
        with session_scope() as s:
            group_id = _group_of(s, conversation_id)
            last = _last_offer(s, conversation_id) if group_id else None
            if last is None or now - last.created_at > WINDOW or rhythm.group_has_open_plan(s, group_id):
                return None
            taken = s.scalar(select(ActivityEvent.id).where(ActivityEvent.type == ACCEPTED,
                                                            ActivityEvent.payload["offer_id"].astext == str(last.id)))
            return None if taken else {"id": last.id, "group_id": group_id, **last.payload}
    except Exception:
        log.warning("could not read the plan offer (conversation=%s)", conversation_id, exc_info=True)
        return None


def says_yes(text: str, offer: dict, user_id: str | None = None, backend=None) -> bool:
    from app.chat import yes_gate
    from app.persistence.confirmations import is_affirmative
    return is_affirmative(text) or yes_gate.agrees(text, offer.get("text") or "", user_id=user_id, backend=backend)


def accept(conversation_id: str, user_id: str, offer: dict, user_timezone: str | None, message_id: int | None) -> None:
    """Background task: the person who said yes starts the plan (and organizes it)."""
    from app.chat import agent_runner
    try:
        with session_scope() as s:
            s.add(ActivityEvent(group_id=offer["group_id"], actor_type="user", actor_id=_uuid(user_id), type=ACCEPTED,
                                payload={"conversation_id": str(conversation_id), "offer_id": str(offer["id"])}))
    except Exception:
        log.warning("could not record the accepted offer", exc_info=True)
    # "Plan it again" (app/chat/again.py) carries its own request, worked out from the past plan
    ask = offer.get("ask") or f"Yes, start a plan for the group: {offer.get('idea') or 'what we just talked about'}"
    agent_runner.run_for_message(conversation_id, user_id, ask, user_timezone, message_id)
