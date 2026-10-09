"""After a plan completes: turn what happened into long-term memory (MEMORY.md §4.5).

Gemini reads the plan (who came, what was chosen, what people said) and proposes
  group_fact         "usually meets on Fridays"           -> store ("group", id, "facts")
  user_note          "tends to prefer quiet places"       -> store ("user", id, "notes")
  profile_candidate  a concrete change to someone's profile -> a memory_suggestion they accept
Then the group summary and everyone's learned signals are refreshed. Safe to run twice:
near-duplicate notes merge and identical pending suggestions are not repeated.

Never kept: guests, anyone who declined the plan, fields a person declined to share, or
anything the extractor offers about someone who was not in the plan.
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select

from app.data import directory
from app.db.models import Group, Message, MemorySuggestion, Plan, PlanOption, PlanParticipant, User, UserPreferences
from app.db.session import session_scope
from app.memory import notes, signals
from app.memory import store as store_mod
from app.memory.preferences import FIELDS, PreferenceError, _clean
from app.persistence.messages import _uuid

log = logging.getLogger(__name__)

MAX_MESSAGES = 60
MAX_MESSAGE_CHARS = 300


class Candidate(BaseModel):
    type: Literal["group_fact", "user_note", "profile_candidate"]
    text: str = ""                                  # group_fact / user_note: the note itself
    kind: Literal["preference", "habit", "venue", "norm"] = "habit"
    person: str | None = None                       # first name of someone IN the plan (user_note / profile_candidate)
    field: str | None = None                        # profile_candidate: dietary | cuisines_like | cuisines_dislike | vibes | budget_tier
    value: str | None = None
    quote: str | None = None
    confidence: float = 0.6


class Extraction(BaseModel):
    candidates: list[Candidate] = []
    group_summary: str | None = None                # one or two sentences about this group's habits


RULES = """You maintain SeatAll's long-term memory for a group of friends who plan outings.
Read the finished plan below and propose only DURABLE, USEFUL memories.

- group_fact: a lasting pattern of the group ("usually goes out on Fridays", "loved Kinmont", "avoids Wicker Park"). Write it as a group habit, never as one person's private detail.
- user_note: a lasting tendency of ONE named participant ("prefers quiet places"). `person` is their first name exactly as listed in participants.
- profile_candidate: a concrete change to one participant's profile that they implied more than once or clearly meant. `field` is one of dietary, cuisines_like, cuisines_dislike, vibes, budget_tier; `value` is what to set; `quote` is their words.
- group_summary: one or two sentences about how this group tends to go out.

Do NOT propose: anything one-off ("not sushi tonight"); anything about people not listed as participants or about guests; anything for a field listed in declined_fields for that person; health details beyond dietary needs; contact details; anything you are guessing. If nothing durable happened, return no candidates. Fewer, better memories."""


# Words that mean a free-text note is about a profile field. If anyone in the plan declined to share that
# field, no note about it is kept (a rule in the prompt is not enough — this is enforced in code).
FIELD_WORDS = {
    "dietary": ("vegan", "vegetarian", "pescatarian", "gluten", "halal", "kosher", "dairy", "lactose", "allerg", "diet"),
    "budget_tier": ("budget", "cheap", "expensive", "afford", "pricey", "price", "$"),
    "home_area": ("lives in", "live in", "neighborhood", "neighbourhood", "commute", "home"),
    "home_address": ("address", "lives at"),
}


def touches_declined(text: str, declined_fields: set[str]) -> bool:
    lowered = text.lower()
    return any(word in lowered for field in declined_fields for word in FIELD_WORDS.get(field, ()))


def llm_extractor(context: dict) -> Extraction:
    """Ask Gemini for candidate memories (structured output)."""
    from langchain.chat_models import init_chat_model
    from langchain_core.messages import HumanMessage, SystemMessage

    llm = init_chat_model(model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), model_provider="google_vertexai",
                          project=os.getenv("GCP_PROJECT_ID"), location=os.getenv("GCP_LOCATION", "us-central1"),
                          temperature=0).with_structured_output(Extraction)
    return llm.invoke([SystemMessage(content=RULES), HumanMessage(content=json.dumps(context, default=str))])


def _gather(session, plan: Plan) -> tuple[dict, dict]:
    """The context the extractor sees, and the people it may talk about (first name -> user id)."""
    parts = session.scalars(select(PlanParticipant).where(
        PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None),
        PlanParticipant.response_status.in_(("accepted", "pending"))))
    people, declined, names = {}, {}, []
    for part in parts:
        user = session.get(User, part.user_id)
        first = user.display_name
        prefs = session.get(UserPreferences, user.id)
        people.setdefault(first.lower(), []).append(user.id)
        declined[first] = list(prefs.declined_fields) if prefs else []
        names.append(first)
    unique = {name: ids[0] for name, ids in people.items() if len(ids) == 1}      # ambiguous first names are skipped

    group = session.get(Group, plan.group_id) if plan.group_id else None
    chosen = session.get(PlanOption, plan.selected_option_id) if plan.selected_option_id else None
    options = [o.name for o in session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank))]
    conv_ids = _plan_conversations(session, plan)
    rows = session.scalars(select(Message).where(
        Message.conversation_id.in_(conv_ids), Message.created_at >= plan.created_at, Message.sender_type.in_(("user", "agent")),
        Message.text.is_not(None)).order_by(Message.id.desc()).limit(MAX_MESSAGES)) if conv_ids else []
    transcript = []
    for m in reversed(list(rows)):
        who = "SeatAll" if m.sender_type == "agent" else (session.get(User, m.sender_user_id).display_name if m.sender_user_id else "?")
        transcript.append({"who": who, "text": m.text[:MAX_MESSAGE_CHARS]})
    return {
        "group": group.name if group else None,
        "participants": names, "declined_fields": declined,
        "outing": {"venue": chosen.name if chosen else None, "when": plan.start_at, "party_size": plan.party_size},
        "options_considered": options, "messages": transcript,
    }, unique


def _plan_conversations(session, plan: Plan) -> list:
    from app.db.models import Conversation
    ids = list(session.scalars(select(Conversation.id).where(Conversation.plan_id == plan.id)))
    origin = _uuid(plan.thread_id)
    if origin and session.get(Conversation, origin) is not None:
        ids.append(origin)
    return ids


def consolidate_plan(plan_id: str, extractor=None, store=None) -> dict:
    """Extract and save long-term memories from a finished plan; returns what was kept."""
    extractor = extractor or llm_extractor
    pid = _uuid(plan_id)
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            raise ValueError("Plan not found")
        context, people = _gather(s, plan)
        group_id, started, participants = plan.group_id, plan.start_at, list(people.values())
        declined = {name.lower(): set(fields) for name, fields in context["declined_fields"].items()}
        plan_uuid = plan.id

    extraction = extractor(context)
    store = store or store_mod.get_store()
    kept = {"group_facts": 0, "user_notes": 0, "suggestions": 0, "dropped": 0}

    for c in extraction.candidates:
        name = (c.person or "").strip().lower()
        who = people.get(name)                                  # only people in the plan, by unique first name
        field_declined = c.field in declined.get(name, set())   # they chose not to share this field
        if c.type != "profile_candidate" and touches_declined(c.text, set().union(*declined.values())):
            kept["dropped"] += 1                                # a note about something someone declined to share
            continue
        try:
            if c.type == "group_fact" and group_id and c.text.strip():
                notes.add_note(store, notes.group_ns(group_id), c.text.strip(), c.kind, str(plan_uuid), c.confidence)
                kept["group_facts"] += 1
            elif c.type == "user_note" and who and c.text.strip():
                notes.add_note(store, notes.user_ns(who), c.text.strip(), c.kind, str(plan_uuid), c.confidence)
                kept["user_notes"] += 1
            elif c.type == "profile_candidate" and who and c.field in FIELDS and c.value and not field_declined:
                if _suggest(who, plan_uuid, c):
                    kept["suggestions"] += 1
                else:
                    kept["dropped"] += 1
            else:
                kept["dropped"] += 1
        except Exception:
            log.exception("could not keep candidate %r", c)
            kept["dropped"] += 1

    with session_scope() as s:
        group = s.get(Group, group_id) if group_id else None
        if group is not None:
            if extraction.group_summary:
                group.summary = extraction.group_summary.strip()[:600]
            if started:
                group.last_meetup_at = max(filter(None, [group.last_meetup_at, started]))
    signals.refresh_many(participants)
    directory.refresh()
    return kept


def _suggest(user_id, plan_id, c: Candidate) -> bool:
    """File a profile candidate as a suggestion unless it changes nothing or is already pending."""
    try:
        value = _clean(c.field, [v for v in c.value.split(",")])
    except PreferenceError:
        return False
    shown = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
    with session_scope() as s:
        prefs = s.get(UserPreferences, user_id)
        current = getattr(prefs, c.field, None) if prefs else None
        have = [str(x).lower() for x in (current if isinstance(current, list) else [current] if current is not None else [])]
        if all(str(v).lower() in have for v in (value if isinstance(value, list) else [value])):
            return False                                                                    # already true
        if s.scalar(select(MemorySuggestion.id).where(MemorySuggestion.user_id == user_id, MemorySuggestion.field == c.field,
                                                       MemorySuggestion.value == shown, MemorySuggestion.status == "pending")):
            return False                                                                    # already offered
        s.add(MemorySuggestion(user_id=user_id, plan_id=plan_id, field=c.field, value=shown,
                               quote=(c.quote or shown)[:500]))
    return True
