"""What the agent is told about the current plan, rebuilt from the database at every model step.

The transcript is only a short window (see orchestrator.trim), so facts must not depend on it.
This block carries the plan's real state, including the `option_id`s the booking tools need, and
says plainly that it is authoritative. It holds only what the group may see: who is in and how they
answered, never anyone's preferences, calendar or private notes.
"""

import logging

from sqlalchemy import select

from app.agents import plan_status
from app.db.models import Booking, Group, Guest, PendingAction, PlanOption, PlanParticipant, PlanSuggestion, User
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence import votes
from app.persistence.messages import _uuid
from app.persistence.plan_edits import BUDGET_WORDS, when_text

log = logging.getLogger(__name__)
MAX_OPTIONS, MAX_OTHER_PLANS = 8, 5


def _when(plan) -> str:
    return when_text(plan.start_at, plan.timezone) + f" ({plan.timezone})" if plan.start_at else "not set yet"


def _plan_line(plan) -> str:
    return f"- {plan.id} — {plan.title or 'Untitled plan'} — {plan.status} — {_when(plan)}"


def _waiting_line(s, plan_id, user_id) -> str:
    """The proposals this person was shown and hasn't answered (pending_actions, one per kind), as facts with what to
    do next. Asked again with no tool call, the agent improvised "I need a clear yes" or "I'm not sure if that's a
    yes" (6 runs of 6): the summary was out of sight and nothing said what a reply that isn't a go-ahead calls for.
    All of them, not the latest only: "make it 10pm" to a booking summary leaves the booking waiting next to the move.
    Only the speaker's own: nobody else can confirm them."""
    from datetime import datetime, timezone
    rows = s.scalars(select(PendingAction).where(
        PendingAction.plan_id == plan_id, PendingAction.user_id == user_id, PendingAction.status == "pending",
        PendingAction.expires_at > datetime.now(timezone.utc)).order_by(PendingAction.created_at))
    summaries = list({p.kind: p.summary for p in rows}.values())       # the newest of each kind, oldest kind first
    if not summaries:
        return ""
    return (f"\n- Waiting for this person's go-ahead on: {' | '.join(summaries)} Their message now: a go-ahead -> the same call "
            "carries it out; a change (a time, a place, who's coming) -> act on the change; anything else -> ask once, "
            "briefly, whether to go ahead with exactly this or what to change (never say their reply was unclear or "
            "ask them to type \"yes\").")


def _group_chat_line(chat_id: str) -> str:
    """In a group's chat, who a plan is for is already known: the agent asked "who's joining?" or "should I make a
    plan?" after "@SeatAll Lincoln Park Zoo on Saturday afternoon?" (scenario traces), because nothing said whose chat
    this is. '' outside a group chat."""
    from app.data.directory import USERS
    from app.services import resolution
    group = resolution.group_for_chat(chat_id)
    if not group:
        return ""
    names = [USERS[m["user_id"]].get("name") for m in group["members"]
             if m["status"] == "active" and m["user_id"] in USERS]
    return (f"\nThis is the {group['name']} group's chat ({', '.join(n for n in names if n)}). An outing suggested here "
            "(\"the zoo on Saturday?\") is a plan for the whole group unless someone says it's only some of them: don't "
            "ask who's joining, start it (resolve_participants with no names takes the group).")


def _last_outings_line(s, group_id) -> str:
    """Where this group went last (2026-11-04): "same as last time" or "the usual place" had nothing to go on. ''
    without a group or a past outing with a place."""
    from app.services import rhythm
    if group_id is None:
        return ""
    try:
        went = rhythm.last_outings(s, group_id)
    except Exception:
        log.warning("could not read the group's last outings", exc_info=True)
        return ""
    if not went:
        return ""
    return ("\nWhere this group went last (past outings, newest first; for \"same as last time\" or \"the usual place\"): "
            + "; ".join(f"{o['place']}, {o['when']}" + (f", for {o['party']}" if o["party"] else "") for o in went)
            + ". These are over: never act on them, start a new plan.")


def build(chat_id: str, plan_id: str | None, user_id: str, routing: dict | None = None, at_home: bool = False,
          said_when: str | None = None) -> str:
    """The "This plan" block for the system prompt ('' if it cannot be built; the run goes on). `routing` (live mode
    only) says whether the venue search is left out (a plan at someone's home), for the next step. `at_home`: no
    budget line (there is no bill to share). `said_when`: the day and time the person gave in this message, worked out
    in code ("Sat Oct 24, evening"); it makes the next step "save it" when they are the organizer."""
    try:
        with session_scope() as s:
            plan = plan_store.current_plan(s, chat_id, plan_id) if plan_id else plan_store.current_plan(s, chat_id)
            others = [p for p in plan_store.chat_plans(s, chat_id) if plan is None or p.id != plan.id][:MAX_OTHER_PLANS]
            other_lines = ("\n\nOther plans in this chat (use switch_plan with the id only if the person is clearly talking about one):\n"
                           + "\n".join(_plan_line(p) for p in others)) if others else ""
            if plan is None:
                from app.db.models import Conversation
                chat_group = s.scalar(select(Conversation.group_id).where(
                    Conversation.id == _uuid(chat_id), Conversation.kind == "group")) if _uuid(chat_id) else None
                return ("# This plan\nThis chat has no plan yet. One is created when you resolve who is joining "
                        "(or when the organizer gives a day and time: set_plan_time). "
                        "Don't call tools that need a plan until then." + _group_chat_line(chat_id)
                        + _last_outings_line(s, chat_group) + other_lines)

            me = _uuid(user_id)
            parts = list(s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id).order_by(PlanParticipant.created_at)))
            names = {u.id: u.display_name for u in s.scalars(select(User).where(User.id.in_([p.user_id for p in parts if p.user_id])))}
            guests = {g.id: g.display_name for g in s.scalars(select(Guest).where(Guest.id.in_([p.guest_id for p in parts if p.guest_id])))}
            people = ", ".join(
                f"{names.get(p.user_id) or guests.get(p.guest_id) or 'Someone'}"
                f"{' (guest)' if p.guest_id else ''}{' [organizer]' if p.is_organizer else ''}: {p.response_status}" for p in parts)
            speaker = next((p for p in parts if p.user_id == me), None)
            who = ("the organizer" if speaker and speaker.is_organizer else "a participant") if speaker else "NOT in this plan"

            summary = votes.summary(s, plan)
            tally = {o["option_id"]: o["votes"] for o in summary["options"]}
            pick = plan_status.group_pick(summary)
            options = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank).limit(MAX_OPTIONS)))
            option_lines = "\n".join(
                f"  {o.rank}. {o.name} — option_id {o.id} — "
                + (f"event ({(o.snapshot or {}).get('when')}, tickets: {(o.snapshot or {}).get('link')}; not bookable here)" if o.source == "events"
                   else f"{int(o.match_score)}% match")
                + f" — {tally.get(str(o.id), 0)} vote(s)"
                + (f" — recommended by {' and '.join(o.snapshot['recommended_by'])}" if (o.snapshot or {}).get("recommended_by") else "")
                for o in options) or "  (none yet: search and rank venues first)"

            booking = s.scalar(select(Booking).where(Booking.plan_id == plan.id, Booking.status.in_(("held", "confirmed"))))
            if booking is not None:
                venue = s.get(PlanOption, booking.option_id).name
                booking_line = (f"{booking.status} at {venue} for {booking.party_size}, "
                                f"{when_text(booking.start_at, plan.timezone)}, code {booking.confirmation_number}. "
                                "Cancelling it goes through cancel_booking, which looks up the fee and waits for the "
                                "organizer's yes")
            else:
                booking_line = "none"
                last = s.scalar(select(Booking).where(Booking.plan_id == plan.id).order_by(Booking.created_at.desc()))
                if last is not None and last.status == "cancelled" and last.cancelled_reason == "by_venue":
                    booking_line = (f"none. The venue cancelled the earlier reservation at {s.get(PlanOption, last.option_id).name} "
                                    f"({when_text(last.start_at, plan.timezone)}); nobody was charged. Offer to find another table "
                                    "(another time or another option) and book again only when the organizer confirms")

            budget_line = (f"{BUDGET_WORDS[plan.budget_tier]} (set for this plan: use it when ranking, even after people join or leave)"
                           if plan.budget_tier else "not set for this plan (from people's profiles)")

            open_suggestions = []
            for sug in s.scalars(select(PlanSuggestion).where(PlanSuggestion.plan_id == plan.id, PlanSuggestion.status == "open")):
                by = s.get(PlanParticipant, sug.participant_id)
                what = (f"time {when_text(sug.proposed_start_at, plan.timezone)}" if sug.kind == "time"
                        else f"venue {s.get(PlanOption, sug.proposed_option_id).name}" if sug.kind == "venue" else (sug.note or "other"))
                open_suggestions.append(f"{names.get(by.user_id, 'Someone')}: {what}")

            # the area each option was found for: "" = found with no area, None = an option older than that record
            found_for = [((o.snapshot or {}).get("found_for_area") or "") if "found_for_area" in (o.snapshot or {}) else None
                         for o in options]
            group = s.get(Group, plan.group_id) if plan.group_id else None
            step = plan_status.next_step(plan_status.facts(s, plan), plan.area_preference,
                                         can_search=(routing or {}).get("restaurants") != "none", found_for=found_for,
                                         organizer_said=said_when if speaker and speaker.is_organizer else None,
                                         usual_area=((group.norms or {}).get("home_area") if group else None))

            return (
                "# This plan (read from the database just now — authoritative; trust it over anything said earlier)\n"
                f"- Plan {plan.id}: {plan.title or 'untitled'}; status {plan.status}; version {plan.version}\n"
                f"- You are talking with {names.get(me, 'someone')}, {who}\n"
                f"- When: {_when(plan)}; area: {plan.area_preference or 'not set'}; party size: {plan.party_size or 'not set'}\n"
                + ("" if at_home or (routing or {}).get("restaurants") == "none" else f"- Budget: {budget_line}\n")
                + (f"- Occasion: {plan.occasion} (saved on the plan; no need to set it again)\n" if plan.occasion else "") +
                f"- People: {people}\n"
                f"- Options (use these exact option_ids with the booking tools):\n{option_lines}\n"
                f"- Votes: {plan_status.pick_line(pick)}\n"
                f"- Booking: {booking_line}\n"
                f"- Open suggestions: {'; '.join(open_suggestions) or 'none'}"
                + (f"\n- Next step: {step}" if step else "")
                + _waiting_line(s, plan.id, me)
                + _last_outings_line(s, plan.group_id)
                + other_lines)
    except Exception:
        log.exception("could not build the plan context (chat=%s, plan=%s)", chat_id, plan_id)
        return ""
