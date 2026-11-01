"""Where a plan's group decision stands: RSVPs, votes, open suggestions and what is still in the way.

`facts(session, plan)` reads the tables into a plain dict; `blockers(facts)` is pure (no database), so the
event-driven nudges reuse it and it is unit-tested on its own. Only what the group may see is included:
who has answered and who has voted (vote cards already say so in the chat), counts per option, never anyone's
preferences, calendar, contact details or which option a particular person chose.
"""

from sqlalchemy import select

from app.db.models import Booking, Guest, Plan, PlanOption, PlanParticipant, PlanSuggestion, PlanVote, User
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence import votes
from app.persistence.messages import _uuid
from app.persistence.plan_edits import when_text

# In the order they are usually solved; each is a short code plus the facts behind it in `facts`.
NO_OPTIONS = "no_options"            # nothing to vote on yet
NO_TIME = "no_time"                  # the plan has no date and time
PENDING_RSVPS = "pending_rsvps"      # someone invited hasn't said whether they're in
VOTES_MISSING = "votes_missing"      # someone who can vote hasn't
VOTE_TIE = "vote_tie"                # two or more options share the most votes
OPEN_SUGGESTIONS = "open_suggestions"  # a requested change waits for the organizer
BLOCKS_BOOKING = (NO_OPTIONS, NO_TIME)  # the others are open items the organizer may book over


def facts(session, plan: Plan) -> dict:
    """The plan's group state as plain data (names, not ids, for people)."""
    parts = list(session.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id)
                                 .order_by(PlanParticipant.created_at)))
    users = {u.id: u.display_name for u in session.scalars(
        select(User).where(User.id.in_([p.user_id for p in parts if p.user_id])))}
    guests = {g.id: g.display_name for g in session.scalars(
        select(Guest).where(Guest.id.in_([p.guest_id for p in parts if p.guest_id])))}

    def name(p):
        return users.get(p.user_id) or guests.get(p.guest_id) or "Someone"

    tally = votes.summary(session, plan)
    voted = set(session.scalars(select(PlanVote.participant_id).where(PlanVote.plan_id == plan.id)))
    can_vote = [p for p in parts if p.user_id and p.response_status != "declined"]
    names = {o["option_id"]: o["name"] for o in tally["options"]}
    open_sugs = list(session.scalars(select(PlanSuggestion).where(
        PlanSuggestion.plan_id == plan.id, PlanSuggestion.status == "open")))
    booking = session.scalar(select(Booking).where(Booking.plan_id == plan.id, Booking.status.in_(("held", "confirmed"))))
    return {
        "plan_id": str(plan.id),
        "title": plan.title,
        "status": plan.status,
        "when": when_text(plan.start_at, plan.timezone) if plan.start_at else None,
        "organizer": next((name(p) for p in parts if p.is_organizer), None),
        "rsvp": {
            "participants": len(parts),         # everyone on the plan, the organizer and anyone who declined too
            "accepted": sum(p.response_status == "accepted" for p in parts),
            "declined": sum(p.response_status == "declined" for p in parts),
            "pending": sum(p.response_status == "pending" for p in parts),
            "pending_names": [name(p) for p in parts if p.response_status == "pending"],
        },
        "votes": {
            "options": tally["options"],
            "voted": tally["voted"],
            "eligible": tally["eligible"],
            "all_voted": tally["all_voted"],
            "not_voted_names": [name(p) for p in can_vote if p.id not in voted],
            "leading": [{"option_id": i, "name": names.get(i)} for i in tally["leading_option_ids"]],
        },
        "open_suggestions": len(open_sugs),
        "booking": ({"status": booking.status, "venue": session.get(PlanOption, booking.option_id).name}
                    if booking is not None else None),
    }


def blockers(f: dict) -> list[str]:
    """What still stands between this plan and a booking (pure; [] once booked, cancelled or done)."""
    if f["status"] not in plan_store.OPEN or f["booking"] is not None:
        return []
    out = []
    if not f["votes"]["options"]:
        out.append(NO_OPTIONS)
    if not f["when"]:
        out.append(NO_TIME)
    if f["rsvp"]["pending"]:
        out.append(PENDING_RSVPS)
    if f["votes"]["options"] and not f["votes"]["all_voted"]:
        out.append(VOTES_MISSING)
    if len(f["votes"]["leading"]) > 1:
        out.append(VOTE_TIE)
    if f["open_suggestions"]:
        out.append(OPEN_SUGGESTIONS)
    return out


def _same_area(a: str | None, b: str | None) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def next_step(f: dict, area: str | None = None, can_search: bool = True,
              found_for: list[str | None] | None = None, organizer_said: str | None = None,
              usual_area: str | None = None) -> str | None:
    """The plan's next step when the data makes it certain (pure), for the plan block: the planning order lived only
    in the prompt, and the scenario traces showed the agent improvising after resolving people (asking the time
    without checking calendars, asking about the activity) and saving an area without searching. None otherwise.
    `can_search` is False when routing leaves the venue search out (a plan at someone's home). `found_for` is the
    area each option was found for (None when an option predates that record: then nothing is said about it).
    `organizer_said`: the day and time the ORGANIZER gave in this message, worked out in code ("Sat Oct 24, evening"):
    the model had to judge that itself, checked calendars first, and never saved "this Saturday evening".
    `usual_area`: the group's usual area (its norms). With no area chosen, places are found there and the agent says
    so; with neither, it searches across Chicago and offers to narrow it down by area (decided 2026-10-24: never default
    silently to the organizer's own neighbourhood, and never hold back places someone asked for)."""
    if f["status"] not in plan_store.OPEN or f["booking"] is not None:
        return None
    if not f["when"]:
        if organizer_said:
            return (f"no time yet, and the organizer gave one in this message ({organizer_said}): save it with "
                    "set_plan_time first, then check calendars and mention anyone who may not be free then")
        if f["rsvp"]["participants"] < 2:
            return None                      # who's coming comes first (a private chat may not have said yet)
        return "no time yet: call check_availability before asking anyone what time suits them"
    if not f["votes"]["options"] and area and can_search:
        return f"a time and an area ({area}) but no places yet: search for places in {area} in this reply"
    if not f["votes"]["options"] and not area and can_search:
        if usual_area:
            return (f"a time but no area chosen yet: find places in {usual_area}, where this group usually goes, and "
                    "say so in a few words so they can pick another area")
        return "a time but no area chosen yet: find places across Chicago, and offer to narrow it down by area"
    if f["votes"]["options"] and area and can_search and found_for and None not in found_for \
            and not any(_same_area(a, area) for a in found_for if a != ""):
        before = ", ".join(sorted({a for a in found_for if a})) or ""
        when = f"for {before}" if before else "before an area was set"
        return (f"the places so far were found {when}; the plan's area is now {area}: search for places in {area} "
                "in this reply")
    if f["votes"]["options"] and f["when"]:
        return _deciding(f)
    return None


def _deciding(f: dict) -> str:
    """Where the group's decision stands once there are places and a time (batch 5): before, the plan block said
    nothing after the search, and the agent improvised. Facts and who acts next, never a line to read out."""
    v, r = f["votes"], f["rsvp"]
    after = []
    if f["open_suggestions"]:
        after.append(f"{f['open_suggestions']} suggested change{'s' if f['open_suggestions'] > 1 else ''} wait"
                     f"{'' if f['open_suggestions'] > 1 else 's'} for the organizer (decide_suggestion)")
    if r["pending"]:
        after.append(f"{r['pending']} of {r['participants']} haven't said if they're in")
    tail = ("; " + "; ".join(after)) if after else ""
    leading = v["leading"]
    if v["eligible"] <= 1:
        return f"places to choose from: the organizer can book whichever they like{tail}"       # alone: no vote needed
    if not v["voted"]:
        return (f"places to vote on and no votes yet: booking needs at least one vote, and anyone in the plan can "
                f"vote, the organizer too (cast_my_vote){tail}")
    if len(leading) > 1:
        return (f"{v['voted']} of {v['eligible']} have voted, tied for the top: "
                f"{' and '.join(o['name'] or 'an option' for o in leading)}; the organizer can book either{tail}")
    if not v["all_voted"]:
        return (f"{v['voted']} of {v['eligible']} have voted, top choice so far: {leading[0]['name']}; the organizer can "
                f"book it now or wait for more votes{tail}")
    return f"everyone has voted: {leading[0]['name']} is the top choice; the organizer can book it (book_reservation){tail}"


VOTE_RULE = "To book, the place needs at least one vote and must be the top choice (a tie for the top is fine)."


def vote_refusal(tally: dict, option_id: str) -> dict | None:
    """The booking rule for votes (pure; Beste, 2026-10-26), the same for the Book button and the chat. None = this
    option may be booked. Not required: everyone voting, the organizer waiting (they vote like anyone, at any time,
    first too), everyone answering the invite. Someone planning alone books without a vote."""
    if tally["eligible"] <= 1:
        return None                                              # alone: their choice is the vote
    leading = tally["leading_option_ids"]
    if not leading:
        return {"reason": "no_votes", "message": "No votes yet. " + VOTE_RULE + " Anyone in the plan can vote, "
                                                 "the organizer too (cast_my_vote)."}
    if option_id not in leading:
        names = {o["option_id"]: o["name"] for o in tally["options"]}
        top = " and ".join(names.get(i) or "another place" for i in leading)
        return {"reason": "not_top_choice", "top_choice": [names.get(i) for i in leading],
                "message": f"{names.get(option_id) or 'That place'} isn't the top choice ({top} has the most votes). "
                           + VOTE_RULE + " A vote for it can change that."}
    return None


def booking_warnings(f: dict, option_id: str) -> list[dict]:
    """What the organizer should know before booking `option_id` over the group (pure).

    Each warning has a `key` that changes whenever its facts do (who is pending, which option leads), so a
    confirmation given for one set of warnings never approves a booking under a different set."""
    out = []
    pending = f["rsvp"]["pending_names"]
    if pending:
        out.append({"code": PENDING_RSVPS, "key": f"{PENDING_RSVPS}:{','.join(sorted(pending))}",
                    "text": f"{len(pending)} of {f['rsvp']['participants']} haven't answered yet ({', '.join(pending)})."})
    return out


def status_for(chat_id: str, user_id: str, plan_ref: str | None) -> dict:
    """The plan status for someone in the plan (the tool's answer); refuses anyone outside it."""
    with session_scope() as s:
        plan = plan_store.current_plan(s, chat_id, plan_ref) if plan_ref else plan_store.current_plan(s, chat_id)
        if plan is None:
            return {"found": False, "message": "There is no plan in this chat yet."}
        member = s.scalar(select(PlanParticipant.id).where(
            PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == _uuid(user_id)))
        if member is None:
            return {"found": False, "message": "Only people in this plan can see where it stands."}
        f = facts(s, plan)
    found = blockers(f)
    # What stops a booking: no place, no time, and no vote at all (VOTE_RULE). Pending answers, missing votes, a tie
    # and open suggestions don't: the organizer may book the top choice over them (a "Heads up" in the summary).
    no_votes = bool(f["votes"]["options"]) and not f["votes"]["voted"] and f["votes"]["eligible"] > 1
    return {"found": True, **f, "blocks_booking": [b for b in found if b in BLOCKS_BOOKING] + (["no_votes"] if no_votes else []),
            "open_items": [b for b in found if b not in BLOCKS_BOOKING and not (no_votes and b == VOTES_MISSING)],
            "vote_rule": VOTE_RULE}


def group_pick(tally: dict) -> dict:
    """What the votes say, from votes.summary(...) (pure):
    "picked" (one option leads), "tie" (several share the lead), or "none" (no votes yet).
    `everyone` is True once every eligible participant has voted."""
    names = {o["option_id"]: o["name"] for o in tally["options"]}
    leading = [{"option_id": i, "name": names.get(i)} for i in tally["leading_option_ids"]]
    status = "none" if not leading else "picked" if len(leading) == 1 else "tie"
    return {"status": status, "leading": leading, "voted": tally["voted"], "eligible": tally["eligible"],
            "everyone": tally["all_voted"], **({"option_id": leading[0]["option_id"], "name": leading[0]["name"]}
                                               if status == "picked" else {})}


def pick_line(pick: dict) -> str:
    """The plan block's sentence about the vote, so "book it" / "the one we picked" is never ambiguous."""
    if pick["status"] == "none":
        return "no votes yet"
    who = f"everyone has voted ({pick['voted']} of {pick['eligible']})" if pick["everyone"] \
        else f"{pick['voted']} of {pick['eligible']} have voted"
    if pick["status"] == "tie":
        return f"{who}; tied between {' and '.join(o['name'] for o in pick['leading'])} — ask the organizer which one"
    lead = "the group's pick is" if pick["everyone"] else "most votes so far:"     # 1 of 5 is not "the group's pick"
    return (f"{who}; {lead} {pick['name']} (option_id {pick['option_id']}). \"Book it\", \"that one\" "
            "or \"the one we picked\" means this option: don't ask which")
