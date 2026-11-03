"""Should SeatAll answer a message in a group or plan chat that doesn't tag it? (live, decided by Jev)

People in a shared chat ask SeatAll things without the tag ("recommend us something", "what do we have as an
option"). Until now only @SeatAll, or answering the question SeatAll just asked, made it reply. The gate adds one
more way, for group and plan chats only (a 1:1 chat with SeatAll always gets a reply and never comes here):

  1. Fixed rules first, no model call: the tag and the answer window are handled before the gate; a pure
     acknowledgement or emoji ("ok", "lol", "haha", "👍") never makes SeatAll speak.
  2. Jev (TypeSafe AI) answers one yes/no question with a probability: is this message asking for something only
     SeatAll would provide (recommendations, options, place details, availability, a booking)? It sees the
     message, a few recent lines of the chat and what SeatAll last said.
  3. SeatAll replies only when that probability is at least SEATALL_GATE_THRESHOLD (0.6). On a live check of a real
     plan chat plus fresh messages (14), friends talking scored at most 0.37 and requests to SeatAll at least 0.70.
     No key, or Jev failing, means quiet: anyone can still tag @SeatAll.

Every decision is logged (decisions point "gate": probability, route run/skip, latency, model). Switch it off with
SEATALL_GATE=off. The probability is the model's own; tune the threshold on real logged data.
"""

import logging
import os
import re
from dataclasses import dataclass

from app.agents import decisions

log = logging.getLogger(__name__)

QUESTION = ("SeatAll is the planning assistant in this chat: it is the one who looks up, suggests and compares places, "
            "checks times and tables, and books. Is this message asking for something only SeatAll would provide, "
            "such as recommendations, the options to choose from, details about a place, availability or a booking, "
            "even if it does not name SeatAll? Messages between the friends themselves (greetings, small talk, "
            "sharing an opinion, agreeing, or asking each other what they think or want) are not.")
RECENT_LINES = 6
MAX_CHARS = 400
_ACK = re.compile(r"^(ok(ay)?|k|kk|lol|lmao|haha+|hehe+|ha|yes|yeah|yep|no|nope|thanks?|thank you|thx|ty|cool|nice|"
                  r"great|sure|sounds good|same|omg|wow|yay|hi|hey|hello|bye|gn|see ya)[.!?\s]*$", re.I)
_backend = None


@dataclass(frozen=True)
class GateDecision:
    run: bool
    probability: float | None
    reason: str          # "jev" | "chatter" | "off" | "unavailable"
    model: str | None


def threshold() -> float:
    return float(os.getenv("SEATALL_GATE_THRESHOLD", "0.6"))


def is_chatter(text: str) -> bool:
    """A pure acknowledgement, greeting or emoji: never worth asking a model about."""
    stripped = (text or "").strip()
    return not re.search(r"[A-Za-z0-9]", stripped) or bool(_ACK.match(stripped))


def _jev():
    """The Jev client (built once), or None when the gate is off or Jev is unavailable."""
    global _backend
    if os.getenv("SEATALL_GATE", "jev").lower() != "jev":
        return None
    if _backend is None:
        try:
            from app.chat.reply_classifier import JevClassifier
            _backend = JevClassifier()
        except Exception:
            log.warning("Jev unavailable for the speak gate; SeatAll answers only when tagged", exc_info=True)
            return None
    return _backend


def _context(conversation_id: str, message_id: int | None) -> dict:
    """A few recent lines of the chat (names, not ids) and what SeatAll last said, for Jev to judge by."""
    from sqlalchemy import select
    from app.db.models import Message, User
    from app.db.session import session_scope
    from app.persistence.messages import _uuid
    cid = _uuid(conversation_id)
    if cid is None or message_id is None:
        return {"recent_chat": [], "seatall_last_said": None}
    with session_scope() as s:
        rows = s.execute(select(Message.sender_type, Message.text, User.display_name)
                         .outerjoin(User, User.id == Message.sender_user_id)
                         .where(Message.conversation_id == cid, Message.id < message_id, Message.deleted_at.is_(None),
                                Message.sender_type.in_(("user", "agent")))
                         .order_by(Message.id.desc()).limit(RECENT_LINES)).all()
    recent = [f"{'SeatAll' if t == 'agent' else (n or 'Someone')}: {(x or '')[:MAX_CHARS]}" for t, x, n in reversed(rows)]
    last_agent = next(((x or "")[:MAX_CHARS] for t, x, _ in rows if t == "agent"), None)
    return {"recent_chat": recent, "seatall_last_said": last_agent}


def decide(conversation_id: str, user_id: str, message_id: int | None, text: str, backend=None) -> GateDecision:
    """Whether SeatAll should answer this untagged group/plan message. Never raises; logs every decision."""
    if is_chatter(text):
        return _log(conversation_id, user_id, text, GateDecision(False, None, "chatter", None), None)
    jev = backend or _jev()
    if jev is None:
        return GateDecision(False, None, "off", None)
    try:
        with decisions.timed() as t:
            p, model = jev.noul({"message": text[:MAX_CHARS], **_context(conversation_id, message_id)}, QUESTION)
    except Exception:
        log.warning("speak gate: Jev failed (conversation=%s); staying quiet", conversation_id, exc_info=True)
        return _log(conversation_id, user_id, text, GateDecision(False, None, "unavailable", None), None)
    return _log(conversation_id, user_id, text, GateDecision(p >= threshold(), round(p, 3), "jev", model), t["ms"])


def _log(conversation_id: str, user_id: str, text: str, d: GateDecision, latency_ms: int | None) -> GateDecision:
    decisions.log_decision("gate", conversation_id=conversation_id, user_id=user_id, input_summary=text,
                           output={"run": d.run, "reason": d.reason, "threshold": threshold()},
                           confidence=d.probability, route="run" if d.run else "skip", latency_ms=latency_ms,
                           model=d.model)
    return d


def gate_then_run(conversation_id: str, user_id: str, text: str, user_timezone: str | None, message_id: int | None) -> None:
    """Background task: ask the gate, and run the agent on this message only if it says so."""
    from app.chat import agent_runner, offer
    d = decide(conversation_id, user_id, message_id, text)
    if d.run:
        agent_runner.run_for_message(conversation_id, user_id, text, user_timezone, message_id)
    elif d.reason == "jev":
        # not a request to SeatAll; friends agreeing on an outing get one offer to start a plan (A4)
        offer.maybe_offer(conversation_id, user_id, message_id, text)
