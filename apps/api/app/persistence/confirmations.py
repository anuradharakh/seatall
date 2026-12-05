"""Code-enforced confirmation for actions that book, cancel or hand over a plan.

Before, the model decided a person had said yes (it set `confirmed=true` itself). A long chat, a
vague "ok" from earlier, or a mistake could therefore book something nobody approved. Now:

  1. The first call for an action never acts. The server stores a proposal (what exactly, for whom,
     until when) and returns its plain-language summary for the agent to show.
  2. The action runs only on a later call that comes in a *later run* (a new message from the same
     person), with the *same details*, while the proposal is still fresh, and only if that person's
     own message reads as a clear yes: a plain yes by the rules (is_affirmative), or a reply Jev reads as clear
     agreement to the exact summary they were shown (app/chat/yes_gate.py, behind hard rules no model can
     overrule). The check reads the person's actual words, not the model's claim.
  3. Any change of detail, a different person, an expired proposal, a reply that isn't a clear yes,
     or the same run trying to approve its own proposal starts over with a new summary. A warning that went away
     between the summary and the yes is not a change (_only_better): the yes was to something worse; a new warning is.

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

_AFFIRM = (r"yes+", r"yeah", r"yea", r"ya", r"yep", r"yup", r"sure", r"ok", r"okay", r"alright", r"confirm",
           r"confirmed", r"go ahead", r"do it", r"book it", r"cancel it", r"proceed", r"please do", r"sounds good",
           r"sounds great", r"sounds perfect", r"that works", r"works for me", r"fine by me", r"correct", r"absolutely",
           r"definitely", r"approved?", r"let'?s do it", r"let'?s go", r"go for it", r"affirmative", r"i agree", r"agreed")
# removed longest first: "do it" taken out of "let's do it" left a bare "let's", so "let's do it" was refused
_AFFIRM_LONGEST_FIRST = sorted(_AFFIRM, key=len, reverse=True)
_NEGATE = (r"no", r"nope", r"not", r"don'?t", r"do not", r"never", r"wait", r"stop", r"hold on", r"hold off",
           r"cancel that", r"change", r"instead", r"but", r"actually", r"however", r"rather", r"different", r"another")
_TAG = re.compile(r"^\s*\[[^\]]*\]\s*")      # the "[Name · id]" prefix group chats put on a message


def _has(patterns: tuple, text: str) -> bool:
    return any(re.search(rf"(?<![a-z']){p}(?![a-z'])", text) for p in patterns)


# Words that may sit around a yes without changing it ("yes please", "ok, I confirm"). Anything else (chatter like
# "lol", a thanks that closes a thread, a new detail) means the message is more than a yes.
_FILLER = {"please", "i", "it", "that", "this", "then", "now", "so", "just", "all", "right", "good", "great", "perfect",
           "fine", "go", "ahead", "and", "the", "seatall", "for", "us", "me", "we"}


def is_affirmative(message: str | None) -> bool:
    """True only for a short message that is nothing but a yes ("yes", "ok, go ahead", "yes please", "confirm").

    Not for "yes but 8pm", "not sure", "no", a question, a long message, or a yes wrapped in other words:
    "lol ok thanks" ends a conversation, it does not approve a booking."""
    text = _TAG.sub("", (message or "")).lower().replace("’", "'")
    if "?" in text:
        return False
    text = re.sub(r"[^a-z' ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?<![a-z'])why not(?![a-z'])", "sure", text)     # "sure why not": the "not" doesn't negate
    if not text or len(text.split()) > MAX_WORDS:
        return False
    if not _has(_AFFIRM, text) or _has(_NEGATE, text):
        return False
    rest = text
    for p in _AFFIRM_LONGEST_FIRST:
        rest = re.sub(rf"(?<![a-z']){p}(?![a-z'])", " ", rest)
    return all(word in _FILLER for word in rest.split())


def said_yes(run: dict, summary: str, plan_id=None, user_id=None) -> bool:
    """Whether the person's message in this run agrees to `summary`: a plain yes (is_affirmative), or else a reply
    Jev reads as clear agreement to exactly that summary (app/chat/yes_gate.py, behind hard rules). Asked once per
    run and summary: the tool checks at confirmed_proposal and again at gate()."""
    message = run.get("user_message") or ""
    if is_affirmative(message):
        return True
    asked = run.setdefault("yes_checks", {})
    if summary not in asked:
        from app.chat import yes_gate
        asked[summary] = yes_gate.agrees(message, summary, plan_id=plan_id, user_id=user_id)
    return asked[summary]


def _canon(params: dict) -> str:
    return json.dumps(params, sort_keys=True, default=str)


def _only_better(proposed: dict, now: dict) -> bool:
    """The same action as the one proposed, where the only change is that warnings went away ("3 of 4 haven't
    answered" and two answered before the yes): the person agreed to something worse, so their yes stands. A new
    warning, or any other change (place, day, time, party, phone, fee), is a new summary to agree to."""
    before, after = dict(proposed), dict(now)
    if "warnings" not in before and "warnings" not in after:
        return False
    old, new = _warning_sets(before.pop("warnings", None)), _warning_sets(after.pop("warnings", None))
    if _canon(before) != _canon(after) or old == new:
        return False
    # every warning now was there before, about the same people or fewer ("pending_rsvps:Anu,Minhae" -> "…:Minhae")
    return all(kind in old and names <= old[kind] for kind, names in new.items())


def _warning_sets(keys) -> dict[str, set[str]]:
    """Warning keys ("pending_rsvps:Alberto,Minhae") as {kind: the names in it}."""
    out: dict[str, set[str]] = {}
    for key in keys or []:
        kind, _, names = str(key).partition(":")
        out[kind] = {n for n in names.split(",") if n}
    return out


# a reply that isn't a go-ahead is usually a comment or a change, not a mistake: the agent acts on a change or asks
# once whether to go ahead, without parroting "that wasn't a clear yes" back at the person (it did, 6 runs of 6)
NOT_A_GO_AHEAD = "Their reply wasn't a go-ahead for this summary (a comment, a question or a change), so nothing was done."
NEXT_AFTER_NO_GO = ("if their message changes something (a time, a place, who's coming), act on that change; otherwise "
                    "ask once, in a few words, whether to go ahead with exactly this summary or what to change. Never "
                    "say their reply was unclear and never ask for a \"yes\".")

NEXT_REPLY = ("reply now: show this summary in your own words and ask for their go-ahead; nothing more to call for it "
              "in this turn (their go-ahead in their next message carries it out)")
SAME_TURN = "Already proposed in this turn: calling it again changes nothing."


def _needs(summary: str, why: str, next_step: str | None = None) -> dict:
    return {
        "needs_confirmation": True,
        "confirmation": {"summary": summary, "expires_in_minutes": int(TTL.total_seconds() // 60)},
        # facts and the next step, not an order to reply (the old "show this summary…" ended runs on the tool's
        # words, batch 1/5): the reply is the model's, and it has to show the summary to get an informed yes
        "message": f"{why} The summary is what the person agrees to; nothing changes before their own go-ahead "
                   "in their next message (in their own words: never ask them to type \"yes\").",
        # "the same call then carries out…" read as "call it again" when the person's words already sounded like a
        # yes ("ok, let's move it to Sunday"): the model called set_plan_time 8 times in one turn and never replied
        # (evals 2026-10-25/27). The next step now says what this turn does: reply, call nothing more for it.
        "next_step": next_step or NEXT_REPLY,
    }


def waiting(plan_id, user_id: str, before: datetime) -> dict | None:
    """This person's latest proposal in this plan still waiting for their yes, made before `before` (an earlier run):
    {"kind", "summary"}, or None."""
    pid, uid = _uuid(plan_id), _uuid(user_id)
    if pid is None or uid is None:
        return None
    with session_scope() as s:
        p = s.scalar(select(PendingAction).where(
            PendingAction.plan_id == pid, PendingAction.user_id == uid, PendingAction.status == "pending",
            PendingAction.created_at < before, PendingAction.expires_at > datetime.now(timezone.utc))
            .order_by(PendingAction.created_at.desc()).limit(1))
        return {"kind": p.kind, "summary": p.summary} if p is not None else None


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
    started = run.get("started_at")
    if started is None or not (run.get("user_message") or "").strip():
        return None
    pid, uid = _uuid(plan_id), _uuid(user_id)
    with session_scope() as s:
        latest = s.scalar(select(PendingAction).where(
            PendingAction.plan_id == pid, PendingAction.user_id == uid, PendingAction.kind == kind,
            PendingAction.status == "pending").order_by(PendingAction.created_at.desc()))
        if latest is None or latest.created_at >= started or latest.expires_at <= datetime.now(timezone.utc):
            return None
        params, summary = dict(latest.params), latest.summary
    return params if said_yes(run, summary, plan_id, user_id) else None


def gate(plan_id, user_id: str, kind: str, params: dict, summary: str, run: dict | None) -> dict | None:
    """None: go ahead (this exact action was proposed earlier and the person just said yes).
    Otherwise a result for the tool to hand back: a proposal waiting for their yes."""
    pid, uid = _uuid(plan_id), _uuid(user_id)
    run = run if run is not None else {}
    started = run.get("started_at")
    now, canon = datetime.now(timezone.utc), _canon(params)
    with session_scope() as s:
        mine = list(s.scalars(select(PendingAction).where(
            PendingAction.plan_id == pid, PendingAction.user_id == uid, PendingAction.kind == kind,
            PendingAction.status == "pending").order_by(PendingAction.created_at.desc())))
        same = next((p for p in mine if _canon(p.params) == canon), None)
        if same is None and mine and _only_better(mine[0].params, params):
            same = mine[0]                    # the latest proposal, with warnings that have since cleared

        if same is not None and same.expires_at > now:
            earlier_run = started is not None and same.created_at < started
            if earlier_run and said_yes(run, same.summary, plan_id, user_id):
                same.status, same.resolved_at = "confirmed", now
                for other in mine:
                    if other is not same:
                        other.status, other.resolved_at = "superseded", now
                return None
            if earlier_run:
                return _needs(same.summary, NOT_A_GO_AHEAD, NEXT_AFTER_NO_GO)
            return {**_needs(same.summary, SAME_TURN), "repeated": True}

        expired_same = same is not None
        for p in mine:
            p.status, p.resolved_at = "superseded", now
        s.add(PendingAction(plan_id=pid, user_id=uid, kind=kind, params=params, summary=summary,
                            created_at=now, expires_at=now + TTL))
    return _needs(summary, "That confirmation expired." if expired_same else "Nothing happens until the person agrees.")
