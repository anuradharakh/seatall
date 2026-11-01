"""Is this reply a yes to what SeatAll asked the person to confirm? (Jev, behind the rules)

Booking, cancelling, moving the time and handing a plan over wait for the person's own yes
(`confirmations.gate`). The rules (`confirmations.is_affirmative`) accept a short, plain yes and nothing else, so
natural replies like "perfect, the 7pm one" or "yes please, book Alpha" were refused and the person was asked again.

  1. The rules first, no model call: a plain yes is a yes.
  2. Hard rules that no model can overrule: a question, more than MAX_WORDS words, any no-word ("not", "wait",
     "but", "instead", "change"…), a conversation closer or a doubt ("thanks", "lol", "I guess", "maybe", "if")
     or no letters at all is never a yes; nor is a reply with no word of agreement or action in it ("friday
     works better for me" is an opinion, not a go-ahead).
  3. What is left goes to Jev with the exact summary the person was shown: does the reply clearly agree to exactly
     that? A yes needs a probability of at least SEATALL_YES_THRESHOLD (0.85).

No key, Jev failing or SEATALL_YES_GATE=off means the rules alone decide, as before. Every Jev decision is logged
(decisions point "yes_gate").
"""

import logging
import os
import re

from app.agents import decisions

log = logging.getLogger(__name__)

QUESTION = ("SeatAll proposed one exact action (seatall_asked) and is waiting for this person's go-ahead. Is their "
            "reply the go-ahead for that action? Agreeing in any words counts, including repeating the place, time or "
            "person from the proposal (\"great, that place\", \"yes, switch it to that day\", \"that time is perfect\"). "
            "It is not a go-ahead if it names something different from the proposal, adds a new request or detail, is "
            "only a place or time with no agreement, or is joining the plan or chatting (\"count me in\", \"can't wait\").")
MAX_CHARS = 400
# a closer, a laugh or a doubt: "lol ok thanks" ends a conversation, "ok I guess" is not consent
_NEVER = re.compile(r"(?<![a-z'])(thanks?|thank you|thx|ty|bye|lol|lmao|haha\w*|hehe\w*|whatever|guess|maybe|perhaps|"
                    r"hmm+|idk|probably|might|think|if|unless|later|ask)(?![a-z'])")
# Jev only weighs a reply that agrees or asks for the action in words: "friday works better for me" or "8 works for
# me too" is an opinion, not a go-ahead (real Jev scored them 0.90 and 0.76 on the held-out set)
_AGREES = re.compile(r"(?<![a-z'])(book|reserve|grab|lock|cancel|move|switch|hand|go|do|perfect|great|awesome|amazing|"
                     r"love it|dope|bet|it is|the one)(?![a-z'])")
_backend = None


def threshold() -> float:
    return float(os.getenv("SEATALL_YES_THRESHOLD", "0.85"))


def could_be_yes(message: str) -> bool:
    """False when the hard rules already say no, so Jev is never asked."""
    from app.persistence.confirmations import _AFFIRM, MAX_WORDS, _NEGATE, _TAG, _has
    text = _TAG.sub("", message or "").lower().replace("’", "'")
    if "?" in text or not re.search(r"[a-z]", text):
        return False
    words = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9:' ]+", " ", text)).strip()
    return (len(words.split()) <= MAX_WORDS and not _has(_NEGATE, words) and not _NEVER.search(words)
            and (_has(_AFFIRM, words) or bool(_AGREES.search(words))))


def _jev():
    """The Jev client (built once), or None when the yes gate is off or Jev is unavailable."""
    global _backend
    if os.getenv("SEATALL_YES_GATE", "jev").lower() != "jev":
        return None
    if _backend is None:
        try:
            from app.chat.reply_classifier import JevClassifier
            _backend = JevClassifier()
        except Exception:
            log.warning("Jev unavailable for the yes gate; only a plain yes confirms", exc_info=True)
            return None
    return _backend


def agrees(message: str, summary: str, *, plan_id=None, user_id=None, backend=None) -> bool:
    """Jev's verdict on a reply the rules refused (only when could_be_yes). Never raises; False when unsure."""
    if not could_be_yes(message):
        return False
    jev = backend or _jev()
    if jev is None:
        return False
    try:
        with decisions.timed() as t:
            p, model = jev.noul({"seatall_asked": (summary or "")[:MAX_CHARS], "person_replied": message[:MAX_CHARS]},
                                QUESTION)
    except Exception:
        log.warning("yes gate: Jev failed (plan=%s); only a plain yes confirms", plan_id, exc_info=True)
        return False
    yes = p >= threshold()
    decisions.log_decision("yes_gate", plan_id=plan_id, user_id=user_id, input_summary=message,
                           output={"yes": yes, "threshold": threshold()}, confidence=round(p, 3),
                           route="yes" if yes else "no", latency_ms=t["ms"], model=model)
    return yes
