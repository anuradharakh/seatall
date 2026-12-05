"""Running the SeatAll agent for a message posted through the conversation API.

Rules (ROLLOUT_PLAN S8): the agent answers `@SeatAll` mentions (and every message in a
user's own assistant conversation); one run per conversation at a time (Postgres
advisory lock); the agent is told who spoke, so preferences apply to the speaker only.
"""

import logging
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.db.models import Conversation, Plan
from app.db.session import get_engine, session_scope
from app.persistence import plans as plan_store
from app.persistence.messages import _uuid, save_message

log = logging.getLogger(__name__)

SORRY = "Sorry, I couldn't finish that. Please try again."
CARD_FIELDS = ("option_id", "place_id", "name", "address", "rating", "price_level", "group_match_score",
               "match_reasons", "maps_url", "table_check",       # the scout's table check, for the card's table line
               # an event card (kind "event"): when, where, price, the ticket link, who listed it, and the availability fit
               "kind", "when", "venue", "price", "is_free", "link", "listed_by", "sources", "confirmed", "category", "fits", "ongoing", "until")


@contextmanager
def conversation_lock(conversation_id: str):
    """Hold a Postgres advisory lock for one conversation; a second run waits its turn."""
    conn = get_engine().connect()
    try:
        conn.execute(text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"), {"k": f"run:{conversation_id}"})
        conn.commit()
        yield
    finally:
        try:
            conn.execute(text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"), {"k": f"run:{conversation_id}"})
            conn.commit()
            conn.close()
        except Exception:
            conn.invalidate()      # dropping the connection releases the lock
            raise


def should_run(kind: str, mentions_agent: bool) -> bool:
    return kind == "assistant" or mentions_agent


def _context(conversation_id: str) -> tuple[str, str, str | None]:
    """(kind, chat id, plan id) for a conversation. Only a plan's own thread names its plan; in any
    other chat the server picks the chat's default plan."""
    with session_scope() as s:
        conv = s.get(Conversation, _uuid(conversation_id))
        thread, plan_id = str(conv.id), None
        if conv.kind == "plan":
            plan = s.get(Plan, conv.plan_id)
            thread, plan_id = plan.thread_id or str(conv.id), str(plan.id)
        return conv.kind, thread, plan_id


def _options_card(places: list, plan_id: str | None = None) -> dict | None:
    """Venue picks as an options card; `plan_id` (when the chat has a plan) lets the UI vote."""
    venues = [{k: v.get(k) for k in CARD_FIELDS if k in v} for v in places or []]
    return ({"venues": venues} | ({"plan_id": plan_id} if plan_id else {})) if venues else None


def _plan_options_card(plan_id: str | None, reply: str) -> dict | None:
    """The plan's options card (so people can vote) when the reply talks about two or more of its options but
    brought no card of its own: the model sometimes lists the other venues in words, and the vote buttons of
    the earlier card are far up the chat."""
    if not plan_id or not reply:
        return None
    card = plan_options_card(plan_id)
    mentioned = [v for v in (card or {}).get("venues", []) if v["name"] and v["name"].lower() in reply.lower()]
    return card if len(mentioned) >= 2 else None


def plan_options_card(plan_id: str | None, limit: int = 5) -> dict | None:
    """The plan's top options as a vote-able options card (None when it has none)."""
    from sqlalchemy import select
    from app.db.models import PlanOption
    pid = _uuid(plan_id) if plan_id else None
    if pid is None:
        return None
    with session_scope() as s:
        options = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == pid).order_by(PlanOption.rank).limit(limit)))
        venues = [{**{k: o.snapshot.get(k) for k in CARD_FIELDS if k in (o.snapshot or {})},
                   "option_id": str(o.id), "name": o.name, "group_match_score": float(o.match_score),
                   "match_reasons": list(o.match_reasons or [])} for o in options]
    return {"venues": venues, "plan_id": str(pid)} if venues else None


ANSWER_WINDOW = timedelta(minutes=10)   # how long a question to someone stays open for their plain-message answer
MAX_ANSWER_CHARS = 300


_ASKS = re.compile(r"\b(i (still )?need|please (provide|tell|confirm|let me know|share|send|say|reply|respond|type|answer)|"
                   r"let me know|tell me|if you('d| would) like|can you|could you|would you|do you want|shall i|"
                   r"which (one|time|day)|what (time|day))\b", re.I)


def asks_something(text: str | None) -> bool:
    """Did this agent message ask the person for something: a question, or a request like "I still need your phone number"?"""
    return bool(text) and ("?" in text or bool(_ASKS.search(text)))


def question_to(conversation_id: str, user_id: str, message_id: int | None) -> str | None:
    """The agent's latest message in the chat, if it is still waiting on THIS person: it was a reply to a message
    from them, is under ten minutes old, and this is the first thing they have said since. None otherwise.
    Whether that message actually asked something is judged separately (asks_something)."""
    cid, uid = _uuid(conversation_id), _uuid(user_id)
    if message_id is None or cid is None or uid is None:
        return None
    from sqlalchemy import select
    from app.db.models import Message
    with session_scope() as s:
        asked = s.execute(select(Message.id, Message.text, Message.created_at, Message.reply_to_id).where(
            Message.conversation_id == cid, Message.sender_type == "agent", Message.id < message_id,
            Message.deleted_at.is_(None)).order_by(Message.id.desc()).limit(1)).first()
        if asked is None or not asked.text or asked.reply_to_id is None:
            return None
        if datetime.now(timezone.utc) - asked.created_at > ANSWER_WINDOW:
            return None
        if s.scalar(select(Message.sender_user_id).where(Message.id == asked.reply_to_id)) != uid:
            return None
        said_since = s.scalar(select(Message.id).where(
            Message.conversation_id == cid, Message.sender_user_id == uid, Message.sender_type == "user",
            Message.id > asked.id, Message.id < message_id).limit(1))
        return asked.text if said_since is None else None


def answers_agent_question(conversation_id: str, user_id: str, message_id: int | None, text: str) -> bool:
    """Is this plain message (no @SeatAll) the answer to a question the agent just asked THIS person?

    True only when the agent's latest message in the chat asks for something (a question or a request), was a reply to a message from
    the same person, is under ten minutes old, and this is the first thing that person has said since. The agent
    still never speaks up on its own: it is answering the person it asked."""
    if len(text) > MAX_ANSWER_CHARS:
        return False
    asked = question_to(conversation_id, user_id, message_id)
    # or a proposal is waiting for their yes: "I'll move it to Sunday, everyone confirms again" asks for a yes without a
    # question mark, and the organizer's plain "yes" was skipped as chatter (test_001, batch 4b run)
    return asked is not None and (asks_something(asked) or waiting_for_yes(conversation_id, user_id))


def yes_to_waiting(conversation_id: str, user_id: str, text: str) -> bool:
    """Whether this plain message is the person's yes to a summary of theirs still waiting in one of this chat's plans
    (the same check the tool makes, confirmations.said_yes). It answers SeatAll even when SeatAll's latest message
    went to someone else: "yes book it" after two friends said they were in was left unanswered."""
    from datetime import datetime, timezone
    from app.persistence import confirmations
    if not text.strip() or len(text) > MAX_ANSWER_CHARS:
        return False
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        plan_ids = [str(p.id) for p in plan_store.chat_plans(s, conversation_id)]
    for pid in plan_ids:
        w = confirmations.waiting(pid, user_id, now)
        if w and confirmations.said_yes({"user_message": text}, w["summary"], pid, user_id):
            return True
    return False


def waiting_for_yes(conversation_id: str, user_id: str) -> bool:
    """Whether this person has a proposal (book, cancel, move, hand off) in one of this chat's plans waiting for their
    yes."""
    from app.persistence import confirmations
    with session_scope() as s:
        plan_ids = [str(p.id) for p in plan_store.chat_plans(s, conversation_id)]
    return confirmations.waiting_for(user_id, plan_ids)


BACKGROUND_MESSAGES = 15       # how much un-mentioned chat the agent is shown, at most
BACKGROUND_CHARS = 300


def unseen_chat(conversation_id: str, message_id: int | None, limit: int = BACKGROUND_MESSAGES) -> list[tuple[str, str]]:
    """What people said in this chat since the agent's last reply, without mentioning it: (user_id, text), oldest first.

    Messages that mentioned the agent already reached it in their own run, and system lines are plan facts the
    agent reads from the tables, so neither is included."""
    cid = _uuid(conversation_id)
    if message_id is None or cid is None:
        return []
    from sqlalchemy import func, select
    from app.db.models import Message
    with session_scope() as s:
        last_reply = s.scalar(select(func.max(Message.id)).where(
            Message.conversation_id == cid, Message.sender_type == "agent", Message.id < message_id)) or 0
        rows = s.execute(select(Message.sender_user_id, Message.text).where(
            Message.conversation_id == cid, Message.id > last_reply, Message.id < message_id,
            Message.sender_type == "user", Message.mentions_agent.is_(False), Message.deleted_at.is_(None),
            Message.text.is_not(None)).order_by(Message.id.desc()).limit(limit)).all()
    return [(str(uid), text[:BACKGROUND_CHARS]) for uid, text in reversed(rows)]


def run_for_message(conversation_id: str, user_id: str, message: str, user_timezone: str | None = None,
                    message_id: int | None = None) -> None:
    """Run the agent on a posted message and save its reply (never raises).

    In a group or plan chat it is also shown what people said since its last reply without mentioning it."""
    from app.agents import runner

    try:
        kind, thread, plan_id = _context(conversation_id)
        with conversation_lock(conversation_id):
            reply, places, ended_on = "", [], None
            background = unseen_chat(conversation_id, message_id) if kind != "assistant" else []
            for event, payload in runner.run_agent_stream(
                    user_id, thread, message, user_timezone, shared=kind != "assistant", persist=False, plan_id=plan_id,
                    background=background):
                if event == "result":
                    reply, places, ended_on = payload.get("reply", ""), payload.get("places", []), payload.get("plan_id")
            ended_on = ended_on or plan_id or plan_store.run_default_plan_id(thread, user_id)
            card = _options_card(places, ended_on) or _plan_options_card(ended_on, reply)
            if reply or card:
                save_message(conversation_id, user_id, reply, sender_type="agent", plan_id=ended_on,
                             card=card, card_type="options" if card else None, reply_to_id=message_id)
    except Exception:
        log.exception("agent run failed (conversation=%s, user=%s)", conversation_id, user_id)
        save_message(conversation_id, user_id, SORRY, sender_type="system")
