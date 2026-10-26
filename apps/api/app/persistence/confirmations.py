"""Code-enforced confirmation for actions that book, cancel or hand over a plan.

Before, the model decided a person had said yes (it set `confirmed=true` itself). A long chat, a
vague "ok" from earlier, or a mistake could therefore book something nobody approved. Now:

  1. The first call for an action never acts. The server stores a proposal (what exactly, for whom,
     until when) and returns its plain-language summary for the agent to show.
  2. The action runs only on a later call that comes in a *later run* (a new message from the same
     person), with the *same details*, while the proposal is still fresh, and only if that person's
     own message reads as a clear yes. The check reads the person's actual words, not the model's claim.
  3. Any change of detail, a different person, an expired proposal, a reply that isn't a clear yes,
     or the same run trying to approve its own proposal starts over with a new summary.

Each proposal can be confirmed once. Direct API calls made by a person's own button click
(e.g. cancelling a booking in the web app) are their own confirmation and do not use this gate.
"""

import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import PendingAction
from app.db.session import session_scope
from app.persistence.messages import _uuid

TTL = timedelta(minutes=10)
MAX_WORDS = 15            # a long message is probably new details or a question, not a bare yes

_AFFIRM = (r"yes", r"yeah", r"yep", r"yup", r"sure", r"ok", r"okay", r"confirm", r"confirmed", r"go ahead", r"do it",
           r"book it", r"cancel it", r"proceed", r"please do", r"sounds good", r"that works", r"correct", r"absolutely",
           r"definitely", r"approved?", r"let'?s do it", r"go for it", r"affirmative", r"i agree", r"agreed")
_NEGATE = (r"no", r"nope", r"not", r"don'?t", r"do not", r"never", r"wait", r"stop", r"hold on", r"hold off",
           r"cancel that", r"change", r"instead", r"but", r"actually", r"however", r"rather", r"different", r"another")
_TAG = re.compile(r"^\s*\[[^\]]*\]\s*")      # the "[Name · id]" prefix group chats put on a message


def _has(patterns: tuple, text: str) -> bool:
    return any(re.search(rf"(?<![a-z']){p}(?![a-z'])", text) for p in patterns)


# Words that may sit around a yes without changing it ("yes please", "ok, I confirm"). Anything else (chatter like
# "lol", a thanks that closes a thread, a new detail) means the message is more than a yes.
_FILLER = {"please", "i", "it", "that", "this", "then", "now", "so", "just", "all", "right", "good", "great", "perfect",
           "fine", "go", "ahead", "and", "the", "seatall"}


def is_affirmative(message: str | None) -> bool:
    """True only for a short message that is nothing but a yes ("yes", "ok, go ahead", "yes please", "confirm").

    Not for "yes but 8pm", "not sure", "no", a question, a long message, or a yes wrapped in other words:
    "lol ok thanks" ends a conversation, it does not approve a booking."""
    text = _TAG.sub("", (message or "")).lower().replace("’", "'")
    if "?" in text:
        return False
    text = re.sub(r"[^a-z' ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text or len(text.split()) > MAX_WORDS:
        return False
    if not _has(_AFFIRM, text) or _has(_NEGATE, text):
        return False
    rest = text
    for p in _AFFIRM:
        rest = re.sub(rf"(?<![a-z']){p}(?![a-z'])", " ", rest)
    return all(word in _FILLER for word in rest.split())


def _canon(params: dict) -> str:
    return json.dumps(params, sort_keys=True, default=str)


def _needs(summary: str, why: str) -> dict:
    return {
        "needs_confirmation": True,
        "confirmation": {"summary": summary, "expires_in_minutes": int(TTL.total_seconds() // 60)},
        # facts and the next step, not an order to reply (the old "show this summary…" ended runs on the tool's
        # words, batch 1/5): the reply is the model's, and it has to show the summary to get an informed yes
        "message": f"{why} The summary is what the person agrees to; nothing changes before their own clear yes "
                   "in their next message.",
        "next_step": "their yes in the next message: the same call then carries out exactly this summary "
                     "(not again in this turn)",
    }


def waiting_for(user_id: str, plan_ids: list) -> bool:
    """Whether this person has a proposal in one of these plans still waiting for their yes."""
    uid, pids = _uuid(user_id), [p for p in map(_uuid, plan_ids) if p]
    if uid is None or not pids:
        return False
    with session_scope() as s:
        return s.scalar(select(PendingAction.id).where(
            PendingAction.user_id == uid, PendingAction.plan_id.in_(pids), PendingAction.status == "pending",
            PendingAction.expires_at > datetime.now(timezone.utc)).limit(1)) is not None


def confirmed_proposal(plan_id, user_id: str, kind: str, run: dict | None) -> dict | None:
    """What this person was asked to confirm, if their message in THIS run is a clear yes to it: the latest pending
    proposal of this kind, made in an earlier run and not expired. Its params are what the tool carries out, so the
    model never has to repeat the details (at the yes it had to, from a trimmed history: "an issue with the option
    ID"). Calling gate() with these params then confirms it. None otherwise."""
    run = run or {}
    started, message = run.get("started_at"), run.get("user_message") or ""
    if started is None or not is_affirmative(message):
        return None
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        latest = s.scalar(select(PendingAction).where(
            PendingAction.plan_id == pid, PendingAction.user_id == uid, PendingAction.kind == kind,
            PendingAction.status == "pending").order_by(PendingAction.created_at.desc()))
        if latest is None or latest.created_at >= started or latest.expires_at <= datetime.now(timezone.utc):
            return None
        return dict(latest.params)


def gate(plan_id, user_id: str, kind: str, params: dict, summary: str, run: dict | None) -> dict | None:
    """None: go ahead (this exact action was proposed earlier and the person just said yes).
    Otherwise a result for the tool to hand back: a proposal waiting for their yes."""
    pid, uid = _uuid(plan_id), _uuid(user_id)
    run = run or {}
    started, message = run.get("started_at"), run.get("user_message") or ""
    now, canon = datetime.now(timezone.utc), _canon(params)
    with session_scope() as s:
        mine = list(s.scalars(select(PendingAction).where(
            PendingAction.plan_id == pid, PendingAction.user_id == uid, PendingAction.kind == kind,
            PendingAction.status == "pending").order_by(PendingAction.created_at.desc())))
        same = next((p for p in mine if _canon(p.params) == canon), None)

        if same is not None and same.expires_at > now:
            earlier_run = started is not None and same.created_at < started
            if earlier_run and is_affirmative(message):
                same.status, same.resolved_at = "confirmed", now
                for other in mine:
                    if other is not same:
                        other.status, other.resolved_at = "superseded", now
                return None
            if earlier_run:
                return _needs(same.summary, "That wasn't a clear yes.")
            return _needs(same.summary, "This was just proposed in this very turn.")

        expired_same = same is not None
        for p in mine:
            p.status, p.resolved_at = "superseded", now
        s.add(PendingAction(plan_id=pid, user_id=uid, kind=kind, params=params, summary=summary,
                            created_at=now, expires_at=now + TTL))
    return _needs(summary, "That confirmation expired." if expired_same else "Nothing happens until the person agrees.")
