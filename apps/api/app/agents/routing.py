"""Outing routing (S24b): Jev answers three short questions about a message; the one SeatAll agent decides.

Jev is the only classifier. One call, three multiple-choice questions (the team's slim sheet, app/registry/
outings.yaml):
  WHAT      the activity (Restaurant Meal, Bar, Show, Activity Venue, Games, Potluck, ...), or a category's
            "not said or other", or `mixed` (two places, one after another), `unclear`, `not_planning`
  WHERE     out | home (at someone's home) | not_said
  OCCASION  none | birthday | date_night | bachelor_bachelorette | ... | other_occasion
It sees the message, a few recent lines of the chat and what the plan is so far. Each answer changes what SeatAll
does: WHAT picks the strategy section and says how it's booked (table, ticket, slot, walk-in, none); WHERE = home
switches to coordination (no venue search); an OCCASION brings its rule group (guest of honor first, a couple,
a holiday, a team, a somber tone). Anything else (budget, dietary, who's coming, how often a group meets) is already
stored elsewhere or found by a tool, so Jev is not asked.

Code only works out FACTS from the answers (no decisions about what to say). For WHAT:
  clear         a confident category (probability >= SEATALL_ROUTING_THRESHOLD, 0.6); the activity is named only
                when it holds >= SEATALL_ROUTING_SPECIFIC (0.85) of its category, else "<category>, activity not said"
  kept          an unsure or not-planning message on a plan that already has a type: keep that type
  unclear       not confident and no type yet: the agent should ask, once (asked_before says if it already did)
  changed       confident, but a different category than the plan's: the agent should confirm before switching
  flip_flop     the category changed twice or more lately: the agent should ask plainly which one
  mixed         two outings at different places in one plan ("dinner then a comedy show")
  not_planning  chatter with no type yet
  unknown       Jev unavailable
WHERE: a confident out/home wins; else an activity that only happens one way (Potluck: home, Bowling: out); else the
plan's earlier answer; else not said. OCCASION: a confident occasion wins and sticks; "none" never erases one. A
couple's occasion (date night, anniversary) is dropped when more than 2 people are in the plan or the group chat
("date night with the girls"). Everything sticks per plan through the decision log (no schema).

SEATALL_ROUTING = shadow (default: label and log only, in the background; the prompt does not change) | on (the
lines and the matching strategy sections reach the agent) | off.
"""

import logging
import os
import threading
import uuid
from dataclasses import dataclass, replace

from app.agents import decisions
from app.registry import outings

log = logging.getLogger(__name__)

SPECIAL = {
    "mixed": ("Two activities at different places, or one after another: dinner then a comedy show, a quick bite before "
              "the movie, pregame at home then the club. NOT mixed: several things at one place ('board games and wine "
              "at my place', 'drag brunch', 'dinner and drinks at the same restaurant'): choose that activity."),
    "unclear": "About planning an outing, but what they want to do is not said yet, e.g. 'let's do something Friday'.",
    "not_planning": ("Not planning what to do: small talk, thanks, logistics like a phone number, 'sounds good', or just "
                     "mentioning something ('there's a new movie out') without suggesting doing it."),
}
WHERE = {
    "out": "Out: at a venue or a public place (a restaurant, a bar, a park, downtown, a neighborhood).",
    "home": "At someone's home: 'at mine', 'my place', 'come over', 'at Sam's place'.",
    "not_said": "Not said: the message and the chat don't say whether it is out or at someone's home.",
}
WHAT_Q = ("A group of friends in Chicago is planning an outing with SeatAll, a planning assistant. Using the message "
          "and the recent chat: WHAT do they want to do? Choose the activity the message or the chat actually says. If "
          "it gives only a category, or an activity that is not in the list, choose that category's 'not said or other' "
          "option instead of guessing. Chicago place names are often neighborhoods or streets (Wicker Park, Lincoln "
          "Park, Hyde Park, Michigan Ave), not an activity or a trip.")
WHERE_Q = ("WHERE will it happen? Choose home only when the message or the chat says it is at someone's home; choose "
           "out when it names a venue, a public place or an activity that only happens out; otherwise not_said.")
OCCASION_Q = ("Is THIS plan for a special occasion? Choose none unless the message or the chat says this plan "
              "celebrates or marks something. An occasion mentioned for another day or another plan is none.")
RECENT_LINES = 6
MAX_CHARS = 400
FLIP_FLOP_WINDOW = 6       # look at this many of the plan's latest routing decisions
COUPLE = "couple"
# How an activity is booked -> what the agent can do about it today (the sheet's "How you book")
BOOKING = {
    "table": "a table: your restaurant tools can search and book it",
    "ticket for a date": "tickets for a fixed date: you can't search or buy tickets yet",
    "time slot": "a time slot booked on the venue's own site: you can't book it",
    "walk-in": "walk-in: nothing to book",
    "none": "no venue to book",
}


def mode() -> str:
    # on by default since S24c batch 7 (2026-10-25): real Jev got the restaurant level right in 378 of 378 calls, the
    # scenarios passed 63 of 63 (off 62), and it used fewer Gemini tokens. Without JEV_API it changes nothing.
    m = os.getenv("SEATALL_ROUTING", "on").lower()
    return m if m in ("off", "shadow", "on") else "on"


def threshold() -> float:
    """How sure Jev must be of a CATEGORY, a WHERE or an OCCASION for it to count."""
    return float(os.getenv("SEATALL_ROUTING_THRESHOLD", "0.6"))


def specific_threshold() -> float:
    """How much of its category's probability an ACTIVITY needs to be named ("Bar") rather than "activity not said"."""
    return float(os.getenv("SEATALL_ROUTING_SPECIFIC", "0.85"))


@dataclass(frozen=True)
class RouteDecision:
    label: str                       # WHAT, Jev's top pick: an activity, a category's any_*, mixed | unclear | not_planning | unknown
    probability: float | None
    runner_up: str | None = None
    runner_up_probability: float | None = None
    model: str | None = None
    latency_ms: int | None = None
    category: str | None = None              # the most likely category (all its options added up)
    category_probability: float | None = None
    maybe: tuple[str, ...] = ()              # the category's likeliest activities, when the activity is not said
    where: str | None = None                 # WHERE, Jev's top pick: out | home | not_said
    where_probability: float | None = None
    occasion: str | None = None              # OCCASION, Jev's top pick: an occasion key or "none"
    occasion_probability: float | None = None


@dataclass(frozen=True)
class RoutingFacts:
    status: str                      # clear | kept | unclear | changed | flip_flop | mixed | not_planning | unknown
    decision: RouteDecision
    current: outings.Outing | None   # the activity to plan with (None when there isn't one)
    previous: outings.Outing | None  # the plan's activity before this message
    asked_before: bool = False
    where: str = "not_said"          # out | home | not_said, for the plan so far
    occasion: outings.Occasion | None = None
    occasion_dropped: str | None = None   # a couple's occasion Jev saw but the headcount rules out
    restaurants: str = "full"        # how much of the restaurant flow and tools this turn needs (route(), S24b2)


# ── Pure: from Jev's answers and the plan's history to facts, and from facts to the agent's lines ─────────────

def _what(decision: RouteDecision, previous_key: str | None, recent_changes: int) -> tuple[str, outings.Outing | None, outings.Outing | None]:
    """(status, current activity, previous activity) from the WHAT answer."""
    reg = outings.load()
    prev = outings.lookup(previous_key)
    label, p = decision.label, decision.probability or 0.0
    if label == "unknown":
        return "unknown", prev, prev
    if label == "mixed" and p >= threshold():
        return "mixed", prev, prev
    if label == "not_planning":                  # chatter never asks a question, however sure Jev is
        return ("kept" if prev else "not_planning"), prev, prev
    cat, cat_p = decision.category, decision.category_probability or 0.0
    if label == "mixed" or decision.runner_up == "mixed":
        # an unsure "mixed" must not dilute the real categories: judge them on what is left
        # ("board games and wine at my place": mixed 0.49, Games 0.47 -> Games, clearly)
        mixed_p = p if label == "mixed" else (decision.runner_up_probability or 0.0)
        cat_p = cat_p / (1 - mixed_p) if mixed_p < 1 else 0.0
    if cat is None or cat_p < threshold():
        return ("kept", prev, prev) if prev is not None else ("unclear", None, None)
    # Named only when Jev is very sure of the activity WITHIN the category (against "not said" and its siblings). The
    # share uses Jev's own category total: rescaling for "mixed" above must not shrink it ("board games and wine at
    # my place": Games 0.79 of At Home's 0.82 is named, even with mixed at 0.15)
    raw_cat_p = decision.category_probability or 0.0
    specific = label in reg and reg[label].category == cat and raw_cat_p > 0 and p / raw_cat_p >= specific_threshold()
    new = reg[label] if specific else outings.unspecified()[outings.category_key(cat)]
    if prev is not None and new.category == prev.category:
        # same category: a named activity refines the plan; "not said" keeps the activity it already has
        return "clear", (new if specific else prev), prev
    if prev is not None:
        return ("flip_flop" if recent_changes >= 1 else "changed"), new, prev
    return "clear", new, prev


def _where(decision: RouteDecision, current: outings.Outing | None, previous_where: str | None) -> str:
    if decision.where in ("out", "home") and (decision.where_probability or 0.0) >= threshold():
        return decision.where
    fixed = {"Out": "out", "Home": "home"}.get(current.where if current else "")
    return fixed or previous_where or "not_said"


def _occasion(decision: RouteDecision, previous_occasion: str | None, people: int | None) -> tuple[outings.Occasion | None, str | None]:
    """(the plan's occasion, a couple's occasion dropped because more than 2 people are in the plan)."""
    seen = outings.occasion(decision.occasion) if (decision.occasion_probability or 0.0) >= threshold() else None
    occ = seen or outings.occasion(previous_occasion)
    if occ is not None and occ.rule_group == COUPLE and people is not None and people > 2:
        return None, occ.key
    return occ, None


def facts(decision: RouteDecision, previous_key: str | None, asked_before: bool, recent_changes: int,
          previous_where: str | None = None, previous_occasion: str | None = None, people: int | None = None) -> RoutingFacts:
    status, current, prev = _what(decision, previous_key, recent_changes)
    if status == "unknown":
        occ = outings.occasion(previous_occasion)
        return RoutingFacts("unknown", decision, current, prev, asked_before, previous_where or "not_said", occ)
    occ, dropped = _occasion(decision, previous_occasion, people)
    return RoutingFacts(status, decision, current, prev, asked_before, _where(decision, current, previous_where), occ, dropped)


def _booking(how: str) -> str:
    return " or ".join(BOOKING.get(h.strip(), h.strip()) for h in how.split(" or ")) if how else ""


CARRY_ON = ("Carry on as usual (who's coming, then check_availability before asking about a time); if you need it, "
            "ask once, briefly, what they'd like to do.")
WITH_IDEAS = ("Carry on as usual (who's coming, then check_availability before asking about a time), and in the same "
              "reply suggest one or two of the ideas below instead of asking what they'd like to do.")
ASKED_ONCE = "You already asked once: carry on with general planning, don't ask again."


def plan_lines(f: RoutingFacts, ideas: str = "") -> list[str]:
    """The plan block's lines about the outing (live mode). Facts and hints, never an order. `ideas`: the outing
    ideas line (A1), for an outing nobody has named yet; it replaces "ask what they'd like" with "suggest these"."""
    carry_on = WITH_IDEAS if ideas else CARRY_ON
    if f.status == "unknown":
        return []
    lines = []
    p = f"{f.decision.probability:.2f}" if f.decision.probability is not None else "?"
    cur = f.current
    if f.status in ("clear", "kept") and cur is not None and cur.key.startswith("any_"):
        # Only the category is known ("let's go out Saturday evening"). Same as "unclear": a bare "ask what they'd
        # like to do" made the agent ask questions instead of starting the plan (scenario traces).
        maybe = " or ".join(outings.lookup(k).name for k in f.decision.maybe if outings.lookup(k))
        lines.append(f"Outing: {cur.name}" + (f" (maybe {maybe})" if maybe else "") + ", activity not said. "
                     + (ASKED_ONCE if f.asked_before else carry_on))
    elif f.status in ("clear", "kept") and cur is not None:
        line = f"Outing: {cur.name} ({cur.category}, {p})."
        if cur.how_to_book and f.where != "home":
            line += f" Booked as {_booking(cur.how_to_book)}."
        hint = cur.hint() if not (f.where == "home" and cur.where == "Either") else ""    # estimates are for going out
        if hint:
            line += f" {hint}. Use these typical values only as a hint, never as a fact or a quote."
        lines.append(line)
    elif f.status == "changed":
        lines.append(f"Outing: was {f.previous.name}, this message looks like {cur.name} ({p}). "
                     "Confirm with them before switching the plan to it.")
    elif f.status == "flip_flop":
        lines.append(f"Outing: has changed more than once (now {cur.name}, before {f.previous.name}). "
                     "Ask plainly which they want, or whether it's a mix.")
    elif f.status == "mixed":
        lines.append("Outing: mixed (more than one place or activity). Plan each part; book only what your tools can.")
    elif f.status == "unclear":
        lines.append("Outing: unclear. " + (ASKED_ONCE if f.asked_before else carry_on))
    if f.status != "not_planning":
        if f.where == "home":
            lines.append("Where: at someone's home. No venue search: coordinate who's coming, the host's address and who brings what.")
        elif f.where == "not_said" and cur is not None and cur.where == "Either":
            lines.append("Where: not said (out, or at someone's home). Ask if it matters for the next step.")
    if ideas:
        lines.append(ideas)
    if f.occasion is not None:
        lines.append(f"Occasion: {f.occasion.name} ({f.occasion.rule_name}), saved on the plan for you: don't set it "
                     f"with update_plan_details, carry on with the plan. {f.occasion.does}")
    return lines


def plan_line(f: RoutingFacts, ideas: str = "") -> str:
    """plan_lines() as one bullet block's text (the prompt puts "- " before the first line)."""
    return "\n- ".join(plan_lines(f, ideas))


def sections(f: RoutingFacts) -> list[str]:
    """The strategy sections to add for this turn (live mode): the activity's (hangouts when it is at someone's home),
    plus celebrations when the plan has an occasion."""
    out = []
    if f.status in ("clear", "kept", "changed") and f.current is not None:
        out.append("hangouts" if f.where == "home" else f.current.section)
    elif f.where == "home" and f.status not in ("unknown", "not_planning"):
        out.append("hangouts")
    if f.occasion is not None:
        out.append("celebrations")
    return list(dict.fromkeys(out))


FULL, SEARCH, NONE = "full", "search", "none"     # how much of the restaurant flow and tools a turn needs (S24b2)


def restaurant_level(f: RoutingFacts, has_venues: bool) -> str:
    """How much of the restaurant flow (strategy/restaurants.md, tables.md) and its tools the agent needs this turn.
      full    everything: Food & Drinks, anything unsure (mixed, unclear, changed, flip-flopping, chatter with no type
              yet, Jev unavailable), and any plan that already has venue options or a booking
      search  find and rank places (Google Places finds bowling alleys, museums, parks too), but no table check and
              no booking: a confident outing out of the house that is not food or drinks (a show, bowling, a trip)
      none    no restaurant flow or tools: a confident plan at someone's home"""
    if has_venues or f.status not in ("clear", "kept") or f.current is None:
        return FULL
    if f.where == "home":
        return NONE
    return FULL if f.current.category == "Food & Drinks" else SEARCH


# ── Jev ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _described(name: str, examples: str, not_this: str) -> str:
    return f"{name}." + (f" Examples: {examples}." if examples else "") + (f" Not this: {not_this}." if not_this else "")


def criteria() -> dict[str, str]:
    """WHAT's options: each activity (with the words from the sheet), a "not said or other" per category, the specials."""
    out = {key: _described(f"{o.name} ({o.category})", o.facts.get("examples", ""), o.facts.get("not_this", ""))
           for key, o in outings.load().items()}
    for key, o in outings.unspecified().items():
        out[key] = (f"{o.category}, but which activity is not said, or it is not in this list. Use this instead of "
                    "guessing an activity.")
    return out | SPECIAL


def occasion_criteria() -> dict[str, str]:
    out = {}
    for key, o in outings.occasions().items():
        if key == "none":
            out[key] = "No special occasion: most plans are just hanging out."
        elif key == "other_occasion":
            out[key] = "A special occasion that is not in this list."
        else:
            out[key] = _described(o.name, o.examples, o.not_this)
    return out


def questions() -> dict[str, tuple[str, dict[str, str]]]:
    return {"what": (WHAT_Q, criteria()), "where": (WHERE_Q, dict(WHERE)), "occasion": (OCCASION_Q, occasion_criteria())}


def _categorise(probs: dict[str, float]) -> tuple[str | None, float | None, tuple[str, ...]]:
    """The most likely category (its activities and its "not said" option added up) and its likeliest activities."""
    totals: dict[str, float] = {}
    for key, p in probs.items():
        o = outings.lookup(key)
        if o is not None:
            totals[o.category] = totals.get(o.category, 0.0) + p
    if not totals:
        return None, None, ()
    cat = max(totals, key=totals.get)
    kinds = sorted((o for o in outings.in_category(cat)), key=lambda o: probs.get(o.key, 0.0), reverse=True)
    maybe = tuple(o.key for o in kinds[:2] if probs.get(o.key, 0.0) >= 0.05)
    return cat, round(totals[cat], 3), maybe


def _top(probs: dict[str, float]) -> tuple[str | None, float | None]:
    if not probs:
        return None, None
    key = max(probs, key=probs.get)
    return key, round(probs[key], 3)


def classify(message: str, recent: list[str], plan_so_far: str | None, backend=None) -> RouteDecision:
    """One Jev call, three questions. Never raises: Jev missing or failing gives label "unknown"."""
    jev = backend or _jev()
    if jev is None:
        return RouteDecision("unknown", None)
    state = {"message": (message or "")[:MAX_CHARS], "recent_chat": recent[-RECENT_LINES:], "plan_so_far": plan_so_far}
    try:
        with decisions.timed() as t:
            answers, model = jev.choices(state, questions())
    except Exception:
        log.warning("routing: Jev failed; label unknown", exc_info=True)
        return RouteDecision("unknown", None)
    what = answers["what"]
    ranked = sorted(what.items(), key=lambda kv: kv[1], reverse=True)
    (top, p), runner = ranked[0], (ranked[1] if len(ranked) > 1 else (None, None))
    cat, cat_p, maybe = _categorise(what)
    where, where_p = _top(answers.get("where", {}))
    occ, occ_p = _top(answers.get("occasion", {}))
    return RouteDecision(top, round(p, 3), runner[0], round(runner[1], 3) if runner[1] is not None else None,
                         model, t["ms"], cat, cat_p, maybe, where, where_p, occ, occ_p)


def _jev():
    from app.chat import gate          # reuse the speak gate's Jev client (one client, one key, one model pin)
    return gate._jev()


# ── The plan's history (decision log) and one routing step for an agent run ─────────────────────────────────────

@dataclass(frozen=True)
class History:
    activity: str | None = None      # the plan's sticky activity key
    where: str | None = None         # out | home, once known
    occasion: str | None = None      # an occasion key, once known
    asked: bool = False              # the agent was already told to ask what they'd like to do
    changes: int = 0                 # category changes among the latest decisions


def _before_the_plan(chat_id: str, plan_id: str) -> list[dict]:
    """The labels saved in this chat just before the plan existed (the message that started it is usually one).
    Only the plan-less ones right before the plan's own first label: an older plan's labels stop the search, so
    last week's brunch never leaks into this week's plan."""
    rows = decisions.decisions(conversation_id=chat_id, point="routing")
    own = [r["id"] for r in rows if r.get("plan_id") == str(plan_id)]
    start = min(own) if own else float("inf")
    before = []
    for r in reversed([r for r in rows if r["id"] < start]):
        if r.get("plan_id"):
            break
        before.append(r)
    return before[::-1]


def _history(plan_id: str | None, chat_id: str) -> History:
    if plan_id:
        rows = _before_the_plan(chat_id, plan_id) + decisions.decisions(plan_id=plan_id, point="routing")
    else:
        rows = decisions.decisions(conversation_id=chat_id, point="routing")
    activity = next((r["output"]["label"] for r in reversed(rows) if r["route"] in ("clear", "changed", "flip_flop")), None)
    where = next((r["output"].get("where") for r in reversed(rows) if r["output"].get("where") in ("out", "home")), None)
    occasion = next((r["output"].get("occasion") for r in reversed(rows) if r["output"].get("occasion")), None)
    asked = any(r["route"] == "unclear" or str(r["output"].get("label") or "").startswith("any_") for r in rows)
    return History(activity, where, occasion, asked,
                   sum(1 for r in rows[-FLIP_FLOP_WINDOW:] if r["route"] in ("changed", "flip_flop")))


def _recent(chat_id: str, user_id: str) -> list[str]:
    """The last few lines of this chat, by name (never ids), for Jev to read the context."""
    from sqlalchemy import select
    from app.db.models import Message, User
    from app.db.session import session_scope
    from app.persistence.messages import resolve_conversation
    with session_scope() as s:
        conv = resolve_conversation(s, chat_id, user_id)
        if conv is None:
            return []
        rows = s.execute(select(Message.sender_type, Message.text, User.display_name)
                         .outerjoin(User, User.id == Message.sender_user_id)
                         .where(Message.conversation_id == conv, Message.sender_type.in_(("user", "agent")))
                         .order_by(Message.id.desc()).limit(RECENT_LINES)).all()
    return [f"{'SeatAll' if t == 'agent' else (n or 'Someone')}: {(x or '')[:MAX_CHARS]}" for t, x, n in reversed(rows)]


def _people(chat_id: str, plan_id: str | None, user_id: str) -> int | None:
    """How many people the outing is for so far: the plan's participants who haven't declined, else the group chat's
    members; None when unknown (a private chat with no plan yet)."""
    from sqlalchemy import func, select
    from app.db.models import Conversation, GroupMember, PlanParticipant
    from app.db.session import session_scope
    from app.persistence.messages import resolve_conversation
    with session_scope() as s:
        if plan_id:
            n = s.scalar(select(func.count()).select_from(PlanParticipant)
                         .where(PlanParticipant.plan_id == uuid.UUID(str(plan_id)), PlanParticipant.response_status != "declined"))
            if n:
                return int(n)
        conv = resolve_conversation(s, chat_id, user_id)
        group_id = s.scalar(select(Conversation.group_id).where(Conversation.id == conv)) if conv else None
        if group_id:
            return int(s.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == group_id)))
    return None


def _has_venues(plan_id: str | None) -> bool:
    """The plan already has venue options or a booking (then the restaurant flow always stays)."""
    if not plan_id:
        return False
    from sqlalchemy import exists, select
    from app.db.models import Booking, PlanOption
    from app.db.session import session_scope
    pid = uuid.UUID(str(plan_id))
    with session_scope() as s:
        return bool(s.scalar(select(exists().where(PlanOption.plan_id == pid)))
                    or s.scalar(select(exists().where(Booking.plan_id == pid))))


def route(chat_id: str, plan_id: str | None, user_id: str, message: str, backend=None,
          note: dict | None = None) -> RoutingFacts:
    """Ask Jev, work out the facts, log the decision. Never raises. `note` (the run's) gets what this turn's routing
    wrote, so a separate plan started later in the turn can take it over (move_to_new_plan)."""
    try:
        h = _history(plan_id, chat_id)
        prev = outings.lookup(h.activity)
        decision = classify(message, _recent(chat_id, user_id), prev.name if prev else None, backend)
        f = facts(decision, h.activity, h.asked, h.changes, h.where, h.occasion, _people(chat_id, plan_id, user_id))
        f = replace(f, restaurants=restaurant_level(f, _has_venues(plan_id)))
        decision_id = decisions.log_decision(
            "routing", plan_id=plan_id, conversation_id=chat_id, user_id=user_id, input_summary=message,
            output={"label": f.current.key if f.current else decision.label, "jev_top": decision.label,
                    "category": f.current.category if f.current else decision.category,
                    "category_probability": decision.category_probability, "maybe": list(decision.maybe),
                    "runner_up": decision.runner_up, "runner_up_probability": decision.runner_up_probability,
                    "where": f.where, "jev_where": decision.where, "where_probability": decision.where_probability,
                    "occasion": f.occasion.key if f.occasion else None, "jev_occasion": decision.occasion,
                    "occasion_probability": decision.occasion_probability, "occasion_dropped": f.occasion_dropped,
                    "sections": sections(f), "restaurants": f.restaurants,
                    "previous": h.activity, "mode": mode()},
            confidence=decision.probability, route=f.status, latency_ms=decision.latency_ms, model=decision.model)
        replaced = None
        if plan_id and f.status in SURE and f.current is not None:
            replaced = _save_outing(plan_id, f.current.key)
        if note is not None:
            note.update(facts=f, plan_id=plan_id, decision_id=decision_id, replaced=replaced,
                        own_occasion=_own_occasion(decision, f))
        return f
    except Exception:
        log.warning("routing failed (chat=%s)", chat_id, exc_info=True)
        return RoutingFacts("unknown", RouteDecision("unknown", None), None, None)


SURE = ("clear", "changed", "flip_flop")      # routing knows the activity (a change included); "kept"/"unclear" don't move it


def _save_outing(plan_id: str, key: str) -> None:
    """The plan's kind of outing, as the outing sheet's activity id, in `plans.subcategory` (readiness plan: pictures
    by outing type, and what people / groups usually do). A later change ("actually bowling") overwrites it."""
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.persistence.messages import _uuid
    pid = _uuid(plan_id)
    if pid is None or outings.lookup(key) is None:
        return None
    with session_scope() as s:
        plan = s.get(Plan, pid)
        if plan is not None and plan.subcategory != key:
            before, plan.subcategory = plan.subcategory, key
            return (before,)                    # what it replaced (None when the plan had no outing yet)
    return None


def _own_occasion(decision: RouteDecision, f: RoutingFacts) -> str | None:
    """The occasion this message itself names (Jev saw it), not one carried over from the plan's history."""
    if f.occasion is None or (decision.occasion_probability or 0.0) < threshold():
        return None
    seen = outings.occasion(decision.occasion)
    return f.occasion.key if seen is not None and seen.key == f.occasion.key else None


def move_to_new_plan(note: dict | None, old_plan_id: str | None, new_plan_id: str, chat_id: str,
                     user_id: str) -> tuple[bool, dict | None]:
    """A separate plan was started in this turn (start_new_plan): what routing did this turn belongs to the new plan.

    Routing ran before the agent, on the chat's open plan. So: the old plan gets back the outing type it had (routing
    saved this message's over it), the new plan gets this message's outing, this turn's routing decision moves to the
    new plan (so neither plan's history reads the other's), and an occasion carried over from the old plan's history
    is dropped ("a separate brunch" is not the old plan's birthday). Returns (moved, the routing for the rest of the
    turn: live mode only, else None); (False, None) when this turn's routing wasn't about the old plan. Never raises."""
    if not note or note.get("plan_id") is None or str(note["plan_id"]) != str(old_plan_id):
        return False, None
    from app.db.models import ActivityEvent, Plan
    from app.db.session import session_scope
    from app.persistence.messages import _uuid
    try:
        f = note.get("facts")
        if note.get("replaced") is not None:
            with session_scope() as s:
                plan = s.get(Plan, _uuid(old_plan_id))
                if plan is not None:
                    plan.subcategory = note["replaced"][0]
        if f is not None and f.status in SURE and f.current is not None:
            _save_outing(new_plan_id, f.current.key)
        own = note.get("own_occasion")
        if note.get("decision_id"):
            with session_scope() as s:
                row = s.get(ActivityEvent, note["decision_id"])
                if row is not None:
                    payload = dict(row.payload or {})
                    output = dict(payload.get("output") or {})
                    if output.get("occasion") and output["occasion"] != own:
                        output["occasion"] = None
                    output["moved_from_plan"] = str(old_plan_id)
                    row.plan_id, payload["plan_id"], payload["output"] = _uuid(new_plan_id), str(new_plan_id), output
                    row.payload = payload
        note.update(plan_id=new_plan_id, replaced=None)
        if f is None:
            return False, None
        f = replace(f, occasion=outings.occasion(own) if own else None, occasion_dropped=None)
        note["facts"] = f
        return True, (_for_prompt(f, chat_id, new_plan_id, user_id) if mode() == "on" else None)
    except Exception:
        log.warning("could not move routing to the new plan (old=%s new=%s)", old_plan_id, new_plan_id, exc_info=True)
        return False, None


def remember_outing(plan_id: str | None, chat_id: str) -> None:
    """After a run: a plan made during it gets the outing the chat had settled on before it existed. Never raises."""
    if not plan_id:
        return
    try:
        h = _history(plan_id, chat_id)
        if h.activity:
            _save_outing(plan_id, h.activity)
    except Exception:
        log.warning("could not remember the outing (plan=%s)", plan_id, exc_info=True)


def open_outing(f: RoutingFacts) -> bool:
    """They're planning, but no activity is named yet: unclear, or only the category ("let's go out Saturday")."""
    if f.status == "unclear":
        return f.where != "home"
    return f.status in ("clear", "kept") and f.current is not None and f.current.key.startswith("any_")


def for_run(chat_id: str, plan_id: str | None, user_id: str, message: str, note: dict | None = None) -> dict | None:
    """What an agent run needs from routing. Shadow: label in the background and return None (no delay, no
    prompt change). On: label now and return {"line", "sections", "restaurants"} for the prompt (plus "occasion" and
    "food", the activity's yes / maybe / no from the outing sheet, when known). Off: nothing."""
    m = mode()
    if m == "off":
        return None
    if m == "shadow":
        threading.Thread(target=route, args=(chat_id, plan_id, user_id, message), daemon=True).start()
        return None
    return _for_prompt(route(chat_id, plan_id, user_id, message, note=note), chat_id, plan_id, user_id)


def _for_prompt(f: RoutingFacts, chat_id: str, plan_id: str | None, user_id: str) -> dict | None:
    """What the run's prompt gets from routing's facts (live mode)."""
    ideas = ""
    if open_outing(f) and not f.asked_before:        # ideas once: after SeatAll has asked, no more pushing
        from app.agents import outing_ideas
        ideas = outing_ideas.line(chat_id, plan_id, user_id)
    line, secs = plan_line(f, ideas), sections(f)
    # does the activity involve eating (the outing sheet's food column): dietary needs come up only for "yes"
    food = f.current.facts.get("food") if f.status in ("clear", "kept") and f.current is not None else None
    out = {"line": line, "sections": secs, "restaurants": f.restaurants,
           **({"occasion": f.occasion.name} if f.occasion is not None else {}), **({"food": food} if food else {})}
    return out if (line or secs or f.restaurants != FULL or f.occasion is not None or food) else None
