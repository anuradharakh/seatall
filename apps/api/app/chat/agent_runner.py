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
               "match_reasons", "maps_url", "live_cams")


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


def cams_line(places: list, plan_id: str | None, reply: str) -> str:
    """A tappable "Live cameras" line for the venues the reply names that have public cameras nearby.

    The web app turns `[name](seatall://cams/<plan>/<option>)` into a button that opens the place popup on its
    Live tab. Added by the server, not the model: the model only knows a camera count and has no link to give."""
    if not plan_id or not reply or "seatall://" in reply:
        return ""
    links = [f"[{v['name']}](seatall://cams/{plan_id}/{v['option_id']})" for v in places or []
             if v.get("live_cams") and v.get("option_id") and v.get("name") and v["name"].lower() in reply.lower()]
    return ("\n\n📷 Live cameras: " + ", ".join(links[:3])) if links else ""


def _plan_options_card(plan_id: str | None, reply: str) -> dict | None:
    """The plan's options card (so people can vote) when the reply talks about two or more of its options but
    brought no card of its own: the model sometimes lists the other venues in words, and the vote buttons of
    the earlier card are far up the chat."""
    from sqlalchemy import select
    from app.db.models import PlanOption
    pid = _uuid(plan_id) if plan_id else None
    if pid is None or not reply:
        return None
    with session_scope() as s:
        options = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == pid).order_by(PlanOption.rank).limit(5)))
        mentioned = [o for o in options if o.name and o.name.lower() in reply.lower()]
        if len(mentioned) < 2:
            return None
        venues = [{**{k: o.snapshot.get(k) for k in CARD_FIELDS if k in (o.snapshot or {})},
                   "option_id": str(o.id), "name": o.name, "group_match_score": float(o.match_score),
                   "match_reasons": list(o.match_reasons or [])} for o in options]
    return {"venues": venues, "plan_id": str(pid)}


ANSWER_WINDOW = timedelta(minutes=10)   # how long a question to someone stays open for their plain-message answer
MAX_ANSWER_CHARS = 300


_ASKS = re.compile(r"\b(i (still )?need|please (provide|tell|confirm|let me know|share|send|say|reply|respond|type|answer)|"
                   r"let me know|tell me|if you('d| would) like|can you|could you|would you|do you want|shall i|"
                   r"which (one|time|day)|what (time|day))\b", re.I)


def asks_something(text: str | None) -> bool:
    """Did this agent message ask the person for something: a question, or a request like "I still need your phone number"?"""
    return bool(text) and ("?" in text or bool(_ASKS.search(text)))


def answers_agent_question(conversation_id: str, user_id: str, message_id: int | None, text: str) -> bool:
    """Is this plain message (no @SeatAll) the answer to a question the agent just asked THIS person?

    True only when the agent's latest message in the chat asks for something (a question or a request), was a reply to a message from
    the same person, is under ten minutes old, and this is the first thing that person has said since. The agent
    still never speaks up on its own: it is answering the person it asked."""
    cid, uid = _uuid(conversation_id), _uuid(user_id)
    if message_id is None or cid is None or uid is None or len(text) > MAX_ANSWER_CHARS:
        return False
    from sqlalchemy import select
    from app.db.models import Message
    with session_scope() as s:
        asked = s.execute(select(Message.id, Message.text, Message.created_at, Message.reply_to_id).where(
            Message.conversation_id == cid, Message.sender_type == "agent", Message.id < message_id,
            Message.deleted_at.is_(None)).order_by(Message.id.desc()).limit(1)).first()
        if asked is None or not asks_something(asked.text):
            return False
        if datetime.now(timezone.utc) - asked.created_at > ANSWER_WINDOW or asked.reply_to_id is None:
            return False
        if s.scalar(select(Message.sender_user_id).where(Message.id == asked.reply_to_id)) != uid:
            return False
        said_since = s.scalar(select(Message.id).where(
            Message.conversation_id == cid, Message.sender_user_id == uid, Message.sender_type == "user",
            Message.id > asked.id, Message.id < message_id).limit(1))
        return said_since is None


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
            reply = (reply + cams_line(places, ended_on, reply)) if reply else reply
            if reply or card:
                save_message(conversation_id, user_id, reply, sender_type="agent", plan_id=ended_on,
                             card=card, card_type="options" if card else None, reply_to_id=message_id)
    except Exception:
        log.exception("agent run failed (conversation=%s, user=%s)", conversation_id, user_id)
        save_message(conversation_id, user_id, SORRY, sender_type="system")
