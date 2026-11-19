"""Plans, participants and options in Postgres (DATA_MODEL.md §2.3).

A chat finds its current plan by `plans.thread_id` (the conversation id the client
sends, also the agent's LangGraph thread). The agent tools call the `record_*`
helpers; they are best-effort and never break a chat turn. Booking and cancelling
use the strict helpers (`current_plan`, `plan_view`) instead.
"""

import logging
import uuid
from decimal import Decimal

from sqlalchemy import func, select, text, update

from app.db.models import Booking, Conversation, Group, GroupMember, Guest, Plan, PlanOption, PlanParticipant, PlanVote, User
from app.db.session import session_scope
from app.chat.service import ensure_plan_conversation
from app.persistence.messages import _uuid
from app.services.consensus import _price_tier

log = logging.getLogger(__name__)

OPEN = ("draft", "planning", "ready_to_book")      # still being planned
CURRENT = OPEN + ("booked",)                       # what a chat can still act on
PAST_AFTER_HOURS = 4                               # a plan is past this long after it started (a dinner runs ~3 h)
STALE_AFTER_DAYS = 14                              # no time, no booking, nothing said: hidden from lists (2026-11-02)


def is_past(plan: Plan) -> bool:
    """The plan's time has gone by (and the outing is over): it moves from Home to the Plans tab's Past chip and is
    read-only in the app. Worked out from the time, so a booked plan nobody marked done still counts."""
    from datetime import datetime, timedelta, timezone
    return plan.start_at is not None and plan.start_at <= datetime.now(timezone.utc) - timedelta(hours=PAST_AFTER_HOURS)


def current_plan(session, thread_id: str, plan_id: str | None = None) -> Plan | None:
    """The plan a run is about, in the chat `thread_id` (the chat, not the agent's memory key).

    With `plan_id` (resolved by the server and injected into the run): exactly that plan, and only
    if it belongs to this chat and is not finished or cancelled; otherwise None, never another plan.
    Without it: the chat's default plan, the newest one still being planned, else the newest booked one.
    """
    if plan_id is not None:
        pid = _uuid(plan_id)
        plan = session.get(Plan, pid) if pid else None
        return plan if plan is not None and plan.thread_id == thread_id and plan.status in CURRENT else None
    return session.scalar(
        select(Plan)
        .where(Plan.thread_id == thread_id, Plan.status.in_(CURRENT), _not_past())
        .order_by((Plan.status == "booked").asc(), Plan.created_at.desc())
        .limit(1)
    )


def _not_past():
    """A plan whose day hasn't gone by (is_past, in SQL). A past plan is never a chat's default: "Plan it again"
    and any new message start a new plan, not the old draft (2026-11-03)."""
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(hours=PAST_AFTER_HOURS)
    return (Plan.start_at.is_(None)) | (Plan.start_at > cutoff)


def current_plan_id(thread_id: str, plan_id: str | None = None) -> str | None:
    with session_scope() as s:
        plan = current_plan(s, thread_id, plan_id)
        return str(plan.id) if plan else None


def run_default_plan_id(thread_id: str, user_id: str) -> str | None:
    """Which plan a new message in this chat is about: the one the last agent run ended on if it is
    still going (so "yes, cancel it" stays with the plan being discussed), else the chat's default."""
    from app.persistence.messages import last_agent_plan
    focus = last_agent_plan(thread_id, user_id)
    if focus:
        with session_scope() as s:
            plan = current_plan(s, thread_id, focus)
            picked = str(plan.id) if plan is not None and not is_past(plan) else None
        if picked:
            return picked
    return current_plan_id(thread_id)


def chat_plans(session, thread_id: str) -> list[Plan]:
    """Every plan of this chat that is still going (being planned or booked, and not past), default first."""
    return list(session.scalars(
        select(Plan).where(Plan.thread_id == thread_id, Plan.status.in_(CURRENT), _not_past())
        .order_by((Plan.status == "booked").asc(), Plan.created_at.desc())))


def ensure_plan(session, thread_id: str, user_id: str, group_id: str | None = None, plan_id: str | None = None) -> Plan | None:
    """The run's plan if it is still open; otherwise a new one (organizer = this user).

    None when the user is not a real SeatAll user (nothing to attach a plan to).
    """
    organizer = _uuid(user_id)
    if not organizer or session.get(User, organizer) is None:
        return None
    plan = current_plan(session, thread_id, plan_id)
    if (plan is None or plan.status not in OPEN) and plan_id is None:
        # Two tools of one model turn run in parallel ("we're all in Chicago" + "Saturday evening": resolve_participants
        # and set_plan_time), and each made a plan: the time went on one and the run carried on with the other
        # (test_001, batch 6b run). One creator per chat at a time, then look again (held until this transaction ends).
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"seatall:new-plan:{thread_id}"})
        plan = current_plan(session, thread_id)
    if plan is None or plan.status not in OPEN:
        plan = _new_plan(session, thread_id, organizer)
    gid = _uuid(group_id)
    if gid and plan.group_id != gid and session.get(Group, gid) is not None:
        plan.group_id = gid
    return plan


def _new_plan(session, thread_id: str, organizer: uuid.UUID) -> Plan:
    plan = Plan(organizer_id=organizer, thread_id=thread_id, status="planning")
    session.add(plan)
    session.flush()
    session.add(PlanParticipant(
        plan_id=plan.id, user_id=organizer, is_organizer=True, response_status="accepted", seen_at=func.now(),
    ))
    return plan


def start_separate_plan(session, thread_id: str, user_id: str, title: str | None = None) -> Plan | None:
    """A second plan in this chat, for a different outing, while another one is still open (start_new_plan).

    The open plan is left exactly as it is. The speaker organizes the new one; in a group chat it belongs to the
    chat's group (who is coming is resolved next, as for any first plan). None when the user is not a real user."""
    organizer = _uuid(user_id)
    if not organizer or session.get(User, organizer) is None:
        return None
    plan = _new_plan(session, thread_id, organizer)
    cid = _uuid(thread_id)
    gid = session.scalar(select(Conversation.group_id).where(Conversation.id == cid, Conversation.kind == "group")) if cid else None
    if gid is not None:
        plan.group_id = gid
    if title:
        plan.title = title.strip()[:120] or None
    session.flush()
    return plan


def sync_participants(session, plan: Plan, member_ids: list[str]) -> list[uuid.UUID]:
    """Make the plan's member participants match `member_ids` (the organizer stays). Returns who was added."""
    wanted = {u for u in map(_uuid, member_ids) if u and session.get(User, u) is not None}
    wanted.add(plan.organizer_id)
    rows = list(session.scalars(
        select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None))
    ))
    have = {r.user_id for r in rows}
    for row in rows:
        if row.user_id not in wanted and row.response_status != "declined":    # a decline is a record worth keeping
            session.delete(row)
    if wanted - have or any(r.user_id not in wanted and r.response_status != "declined" for r in rows):
        plan.version += 1                               # the roster changed
    for uid in wanted - have:
        session.add(PlanParticipant(
            plan_id=plan.id, user_id=uid, response_status="pending",
            invited_by=plan.organizer_id, plan_prefs_source="self",
        ))
    plan.party_size = len(wanted) - sum(1 for r in rows if r.user_id in wanted and r.response_status == "declined")
    session.flush()
    ensure_plan_conversation(session, plan.id)
    return sorted(wanted - have)


def _tier(price_level) -> int | None:
    tier = _price_tier(price_level)
    return tier if tier and 1 <= tier <= 4 else None


def save_options(session, plan: Plan, ranked: list[dict]) -> list[dict]:
    """Upsert the ranked venues as plan options; returns them with their `option_id`.

    Options from an earlier ranking that are not in this one stay, ranked after the
    new ones (votes and bookings may point at them).
    """
    existing = {
        o.external_id: o
        for o in session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id, PlanOption.source == "google_places"))
    }
    # A place someone recommended stays on top whatever the scores say (see recommend_option).
    pinned = {ext for ext, o in existing.items() if (o.snapshot or {}).get("recommended_by")}
    ranked = sorted(ranked, key=lambda v: v.get("place_id") not in pinned)
    out, rank, seen = [], 0, set()
    for venue in ranked:
        ext = venue.get("place_id")
        if not ext or ext in seen:
            out.append(venue)
            continue
        seen.add(ext)
        rank += 1
        opt = existing.get(ext) or PlanOption(plan_id=plan.id, source="google_places", external_id=ext)
        opt.name = venue.get("name") or ext
        opt.area = venue.get("address")
        opt.price_tier = _tier(venue.get("price_level"))
        opt.rank = rank
        opt.match_score = Decimal(str(min(100, max(0, venue.get("group_match_score") or 0))))
        opt.match_reasons = list(venue.get("match_reasons") or [])
        keep = {"recommended_by": opt.snapshot["recommended_by"]} if (opt.snapshot or {}).get("recommended_by") else {}
        opt.snapshot = {**{k: v for k, v in venue.items()
                           if k not in ("group_match_score", "match_reasons", "option_id", "recommended_by")}, **keep,
                        # the area it was found for (the search's, else the plan's then): a later change of area
                        # makes these places stale, and the plan block's next step says to search again
                        "found_for_area": venue.get("found_for_area") or plan.area_preference}
        session.add(opt)
        session.flush()
        out.append({**venue, "option_id": str(opt.id)})
    for ext, opt in existing.items():
        if ext not in seen:
            rank += 1
            opt.rank = rank
    if pinned:                                          # recommended places first, even if this search didn't return them
        session.flush()
        every = sorted(session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id)),
                       key=lambda o: (o.external_id not in pinned, o.rank))
        for i, o in enumerate(every, start=1):
            o.rank = i
    plan.version += 1                                   # the options people are looking at changed
    return out


def save_event_option(session, plan: Plan, event: dict) -> dict:
    """Make a stored event (the dict events_search.present gives) a plan option, first in rank, so the group can vote on it.
    Choosing it again changes nothing. Returns {option_id, name}."""
    ext = str(event["id"])
    opt = session.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id, PlanOption.source == "events",
                                                  PlanOption.external_id == ext))
    if opt is None:
        others = list(session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)))
        for o in others:
            o.rank += 1                                  # the event the group just chose goes on top
        opt = PlanOption(plan_id=plan.id, source="events", external_id=ext, rank=1, match_score=Decimal("0"), match_reasons=[])
        session.add(opt)
        plan.version += 1                                # the options people are looking at changed
    opt.name = event["title"]
    opt.area = event.get("neighborhood") or event.get("venue")
    previous = opt.snapshot or {}
    opt.snapshot = {"kind": "event", **{k: event.get(k) for k in ("title", "category", "when", "venue", "neighborhood", "address", "price",
                                                                    "is_free", "summary", "link", "listed_by", "sources", "confirmed", "ongoing", "until")},
                    "fits": event.get("fits", previous.get("fits"))}       # choosing it later keeps the fit the search found
    if event.get("group_match_score") is not None:
        opt.match_score = Decimal(str(min(100, max(0, event["group_match_score"]))))
        opt.match_reasons = [event["fits"]] if event.get("fits") else []
    session.flush()
    return {"option_id": str(opt.id), "name": opt.name}


def record_event_options(thread_id: str, user_id: str, events: list[dict], plan_id: str | None = None, on_plan=None) -> dict[str, str]:
    """Tool hook: the search's events become options (so the cards get vote buttons), first result on top. Returns
    {event id: option_id}; empty when there is no plan to attach to."""
    try:
        with session_scope() as s:
            plan = ensure_plan(s, thread_id, user_id, None, plan_id)
            if plan is None:
                return {}
            default_to_chat_group(s, plan, thread_id)
            ids = {}
            for event in reversed(events):                      # the last saved ends on top, so go backwards
                ids[str(event["id"])] = save_event_option(s, plan, event)["option_id"]
            if on_plan:
                on_plan(str(plan.id))
            return ids
    except Exception:
        log.exception("could not record the event options (thread=%s)", thread_id)
        return {}


def record_event_option(thread_id: str, user_id: str, event: dict, plan_id: str | None = None, on_plan=None) -> dict | None:
    """Tool hook: the run's plan (made if the chat has none) gets this event as an option. None if there is no plan to attach to."""
    try:
        with session_scope() as s:
            plan = ensure_plan(s, thread_id, user_id, None, plan_id)
            if plan is None:
                return None
            default_to_chat_group(s, plan, thread_id)
            out = save_event_option(s, plan, event)
            if on_plan:
                on_plan(str(plan.id))
            return {**out, "plan_id": str(plan.id)}
    except Exception:
        log.exception("could not record the event option (thread=%s)", thread_id)
        return None


def recommend_option(plan_id: str, user_id: str, option_id: str) -> dict:
    """Mark a plan option as recommended by this person (they want to share it, whatever the scores say).

    Kept in the option's snapshot (`recommended_by`: names), so re-ranking never drops it and it stays on top."""
    pid, uid, oid = _uuid(plan_id), _uuid(user_id), _uuid(option_id)
    with session_scope() as s:
        opt = s.get(PlanOption, oid) if oid else None
        member = s.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid)) \
            if pid and uid else None
        if opt is None or opt.plan_id != pid or member is None:
            return {"done": False, "message": "That option isn't part of a plan you're in."}
        name = s.get(User, uid).display_name
        by = list((opt.snapshot or {}).get("recommended_by") or [])
        if name not in by:
            by.append(name)
        opt.snapshot = {**(opt.snapshot or {}), "recommended_by": by}
        others = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == pid, PlanOption.id != opt.id)
                                .order_by(PlanOption.rank)))
        opt.rank = 1                                    # on top, the rest keep their order after it
        for i, o in enumerate(others, start=2):
            o.rank = i
        plan = s.get(Plan, pid)
        plan.version += 1
        return {"done": True, "recommended": opt.name, "recommended_by": by}


def default_to_chat_group(session, plan: Plan, thread_id: str) -> None:
    """A plan made in a group chat that never resolved who is coming defaults to that group
    (what resolve_participants does too), so the whole group can see it and vote."""
    conv_id = _uuid(thread_id)
    conv = session.get(Conversation, conv_id) if conv_id else None
    if conv is None or conv.kind != "group":
        return
    count = session.scalar(select(func.count()).select_from(PlanParticipant).where(PlanParticipant.plan_id == plan.id))
    if count != 1:
        return
    members = session.scalars(select(GroupMember.user_id).where(
        GroupMember.group_id == conv.group_id, GroupMember.status == "active"))
    plan.group_id = conv.group_id
    sync_participants(session, plan, [str(m) for m in members])


def record_participants(thread_id: str, user_id: str, group_id: str | None, member_ids: list[str],
                        plan_id: str | None = None, on_plan=None) -> dict:
    """Tool hook: resolving who is coming creates/updates the plan and its participants.
    `on_plan(plan_id)` tells the caller which plan that was (it may be a new one).

    Someone added to a plan made outside a group chat is invited: a bell alert for them and a line in the plan's
    shared chat. (In a group chat everyone already sees the conversation, so nobody is alerted.) Returns
    {"invited": [names], "plan_chat_id": the shared chat's id or None}."""
    from app.persistence import plan_chat           # plan_chat -> chat.service; imported here to keep this module light
    out, line, conv = {"invited": [], "plan_chat_id": None}, None, None
    try:
        with session_scope() as s:
            plan = ensure_plan(s, thread_id, user_id, group_id, plan_id)
            if plan is None:
                return out
            added, pid = sync_participants(s, plan, member_ids), str(plan.id)
            if on_plan:
                on_plan(pid)
            origin = s.get(Conversation, _uuid(thread_id)) if _uuid(thread_id) else None
            in_group_chat = origin is not None and origin.kind == "group"
            conv = s.scalar(select(Conversation.id).where(Conversation.plan_id == plan.id))
            out["plan_chat_id"] = str(conv) if conv else None
            if added and not in_group_chat:
                names = [u.display_name for u in s.scalars(select(User).where(User.id.in_(added)))]
                host = s.get(User, plan.organizer_id).display_name
                what = plan.title or "a plan"
                plan_chat.notify(s, plan, "invited", f"{host} invited you to {what}. Open the plan chat to talk it over.",
                                 only=list(added))
                line = f"{host} invited {' and '.join(names)} to this plan."
                out["invited"] = names
        if line and conv:
            plan_chat.announce(conv, user_id, line, pid)
    except Exception:
        log.exception("could not record participants (thread=%s)", thread_id)
    return out


def open_plan_id(thread_id: str, user_id: str, plan_id: str | None = None, on_plan=None) -> str | None:
    """Tool hook: the run's open plan, created if the chat has none yet (so a constraint said before any plan
    exists, like "somewhere cheaper", is not lost). None when the user is not a real SeatAll user."""
    with session_scope() as s:
        plan = ensure_plan(s, thread_id, user_id, None, plan_id)
        if plan is None:
            return None
        default_to_chat_group(s, plan, thread_id)
        pid = str(plan.id)
    if on_plan:
        on_plan(pid)
    return pid


def participant_user_ids(session, thread_id: str, plan_id: str | None = None) -> list[str]:
    """SeatAll users already in the run's open plan (organizer first); [] when the chat has no plan."""
    plan = current_plan(session, thread_id, plan_id)
    if plan is None or plan.status not in OPEN:
        return []
    rows = session.scalars(select(PlanParticipant).where(
        PlanParticipant.plan_id == plan.id, PlanParticipant.user_id.is_not(None))
        .order_by(PlanParticipant.is_organizer.desc(), PlanParticipant.created_at))
    return [str(r.user_id) for r in rows]


def plan_budget(session, thread_id: str, plan_id: str | None = None) -> int | None:
    """The budget set on the run's plan, if any."""
    plan = current_plan(session, thread_id, plan_id)
    return plan.budget_tier if plan is not None else None


def record_options(thread_id: str, user_id: str, ranked: list[dict], plan_id: str | None = None, on_plan=None) -> list[dict]:
    """Tool hook: ranking writes plan options; returns the venues with `option_id` added."""
    try:
        with session_scope() as s:
            plan = ensure_plan(s, thread_id, user_id, None, plan_id)
            if plan is None:
                return ranked
            default_to_chat_group(s, plan, thread_id)
            out = save_options(s, plan, ranked)
            if on_plan:
                on_plan(str(plan.id))
            return out
    except Exception:
        log.exception("could not record options (thread=%s)", thread_id)
        return ranked


def _iso(dt):
    return dt.isoformat() if dt else None


def _bookable(options_by_id: dict, ids: list) -> list:
    """The leading options that can be booked here: an event is not (its card says Get tickets)."""
    return [i for i in ids if getattr(options_by_id.get(str(i)), "source", None) != "events"]


def _event_fields(option: PlanOption) -> dict:
    """What the plan screen shows for an event option (no photo, no Book): when, where, price and the ticket link."""
    if option.source != "events":
        return {"kind": "place"}
    snap = option.snapshot or {}
    return {"kind": "event", "link": snap.get("link"), "when": snap.get("when"), "venue": snap.get("venue"),
            "price": snap.get("price"), "confirmed": snap.get("confirmed", True)}


def _place_id(option: PlanOption) -> str | None:
    """The Google place id behind an option (photos are looked up by it), or None for a place found elsewhere."""
    return option.external_id if option.source == "google_places" else None


def plan_view(session, plan: Plan, viewer: uuid.UUID | None = None) -> dict:
    """The plan as the API returns it: participants, ranked options, votes, bookings.

    `book_option_ids` (the leading options) is only filled for the organizer."""
    from app.persistence import votes
    from app.services import calendar_links
    people = {u.id: u for u in session.scalars(select(User).where(User.id.in_(
        select(PlanParticipant.user_id).where(PlanParticipant.plan_id == plan.id))))}
    guest_names = {g.id: g.display_name for g in session.scalars(select(Guest).where(Guest.id.in_(
        select(PlanParticipant.guest_id).where(PlanParticipant.plan_id == plan.id))))}
    participants_list = list(session.scalars(
        select(PlanParticipant).where(PlanParticipant.plan_id == plan.id).order_by(PlanParticipant.created_at)
    ))
    participants = participants_list
    options = list(session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)))
    options_by_id = {str(o.id): o for o in options}
    bookings = session.scalars(select(Booking).where(Booking.plan_id == plan.id).order_by(Booking.created_at))
    view = {
        "id": str(plan.id),
        "status": plan.status,
        "title": plan.title,
        "thread_id": plan.thread_id,
        "organizer_id": str(plan.organizer_id),
        "group_id": str(plan.group_id) if plan.group_id else None,
        "party_size": plan.party_size,
        "version": plan.version, "revision": plan.revision, "timezone": plan.timezone,
        "start_at": _iso(plan.start_at), "end_at": _iso(plan.end_at),
        "is_past": is_past(plan),
        "cancelled_at": _iso(plan.cancelled_at),
        "selected_option_id": str(plan.selected_option_id) if plan.selected_option_id else None,
        "votes": votes.summary(session, plan),
        "my_vote": votes.my_vote(session, plan.id, viewer) if viewer else None,
        "my_rsvp": next((p.response_status for p in participants_list if p.user_id == viewer), None) if viewer else None,
        "book_option_ids": _bookable(options_by_id, votes.summary(session, plan)["leading_option_ids"]) if viewer == plan.organizer_id else [],
        "participants": [{
            "user_id": str(p.user_id) if p.user_id else None,
            "name": people[p.user_id].display_name if p.user_id in people else guest_names.get(p.guest_id),
            "is_guest": p.guest_id is not None,
            "is_organizer": p.is_organizer,
            "response_status": p.response_status,
        } for p in participants],
        "options": [{
            "id": str(o.id), "name": o.name, "area": o.area, "rank": o.rank,
            "price_tier": o.price_tier, "match_score": float(o.match_score), "match_reasons": o.match_reasons,
            "venue_cancelled_at": (o.snapshot or {}).get("venue_cancelled_at"),
            "place_id": _place_id(o),         # for the venue photo (UX refresh B3)
            **_event_fields(o),
        } for o in options],
        "bookings": [{
            "id": str(b.id), "option_id": str(b.option_id), "status": b.status, "start_at": _iso(b.start_at),
            "party_size": b.party_size, "confirmation_number": b.confirmation_number,
            "cancellation_policy": b.cancellation_policy, "end_at": _iso(b.end_at),
            "cancelled_at": _iso(b.cancelled_at), "cancelled_reason": b.cancelled_reason,
            "cancellation_fee_cents": b.cancellation_fee_cents,
        } for b in bookings],
    }
    # a booked plan's pre-filled Google Calendar link (the .ics file: GET /api/plans/{id}/calendar.ics)
    ev = calendar_links.event(view)
    view["add_to_calendar"] = {"google_url": calendar_links.google_url(ev)} if ev else None
    return view


def mark_seen(session, user_id: uuid.UUID, plan_ids) -> None:
    """This person has opened these plans (their screen, their plan chat or the group chat they live in): from now on
    they are drafts or upcoming on the Plans tab, no longer invitations. Only the first time is kept."""
    ids = [p for p in plan_ids if p]
    if ids:
        session.execute(update(PlanParticipant).where(PlanParticipant.plan_id.in_(ids), PlanParticipant.user_id == user_id,
                                                      PlanParticipant.seen_at.is_(None)).values(seen_at=func.now()))


def get_plan_view(plan_id: str, user_id: str, opened: bool = False) -> tuple[str, dict | None]:
    """('ok', view) | ('not_found', None) | ('forbidden', None) for a participant check.
    `opened`: the person is looking at the plan screen, so it stops being an invitation for them."""
    pid, uid = _uuid(plan_id), _uuid(user_id)
    if not pid:
        return "not_found", None
    with session_scope() as s:
        plan = s.get(Plan, pid)
        if plan is None:
            return "not_found", None
        member = uid and s.scalar(
            select(PlanParticipant.id).where(PlanParticipant.plan_id == pid, PlanParticipant.user_id == uid)
        )
        if not member:
            return "forbidden", None
        if opened:
            mark_seen(s, uid, [pid])
        return "ok", plan_view(s, plan, uid)


def _stale_clause():
    """A plan nobody is moving (decided 2026-11-02): no time, no confirmed booking, and no message or change for
    STALE_AFTER_DAYS. It is hidden from Home and folded away on the Plans tab, never cancelled or deleted: a new
    message, a time or a booking brings it back by itself."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import and_, or_
    from app.db.models import Message
    since = datetime.now(timezone.utc) - timedelta(days=STALE_AFTER_DAYS)
    plan_chat = select(Conversation.id).where(Conversation.plan_id == Plan.id).correlate(Plan).scalar_subquery()
    recent_message = select(Message.id).where(Message.created_at >= since, or_(Message.plan_id == Plan.id, Message.conversation_id == plan_chat)).correlate(Plan).exists()
    booked = select(Booking.id).where(Booking.plan_id == Plan.id, Booking.status == "confirmed").correlate(Plan).exists()
    return and_(Plan.start_at.is_(None), ~booked, Plan.updated_at < since, ~recent_message)


def plan_name(plan: Plan, group=None, others: list[str] | None = None) -> str:
    """What a plan is called: its own title, else its group's ("SeatAll Team plan"), else who else is in it as seen by
    the reader ("Plan with Minhae & Anu", "Plan with Minhae, Anu +2"); never a place (a voted place is a guess)."""
    if plan.title:
        return plan.title
    if group:
        return f"{group.name} plan"
    others = [n.split(" ")[0] for n in (others or []) if n]
    if not others:
        return "Your plan"
    if len(others) <= 2:
        return "Plan with " + " & ".join(others)
    return f"Plan with {others[0]}, {others[1]} +{len(others) - 2}"


def plan_place(session, plan: Plan, booking=None) -> dict:
    """The plan's place right now: the booked one, else the one chosen, else the one with the most votes (a tie goes
    to the higher-ranked), else none (no votes yet). With how many votes it has and how many places there are."""
    options = list(session.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank)))
    chosen_id = booking.option_id if booking else plan.selected_option_id
    if chosen_id:
        option = next((o for o in options if o.id == chosen_id), None) or session.get(PlanOption, chosen_id)
        return {"option": option, "status": "booked" if booking else "chosen", "votes": None, "count": len(options)}
    counts = dict(session.execute(select(PlanVote.option_id, func.count()).where(PlanVote.plan_id == plan.id)
                                  .group_by(PlanVote.option_id)).all())
    top = max(counts.values(), default=0)
    leader = next((o for o in options if top and counts.get(o.id, 0) == top), None)
    return {"option": leader, "status": "leading" if leader else "none", "votes": top or None, "count": len(options)}


def _outing(key: str | None) -> dict | None:
    """The plan's kind of outing (plans.subcategory, set by routing) as {key, name, category} from the outing sheet."""
    from app.registry import outings
    o = outings.lookup(key) if key else None
    return {"key": o.key, "name": o.name, "category": o.category} if o else None


def my_plans(user_id: str, limit: int = 5, past: bool = False, with_stale: bool = True) -> list[dict]:
    """The plans this person is in and that are not over: booked ones and ones still being planned, soonest first.
    With `past`: the ones whose time has gone by (booked, still planning or marked done), most recent first; a past
    booked plan used to stay on Home with a Cancel button that couldn't work.

    Each carries what the home screen shows: the venue (booked, else chosen, else the top option), when, how many
    have said yes, and the group it lives in or its own shared plan chat (so the app can open that chat).
    `with_stale=False` leaves out plans nobody is moving (`_stale_clause`); otherwise each says whether it's `stale`."""
    uid = _uuid(user_id)
    if uid is None:
        return []
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(hours=PAST_AFTER_HOURS)
    mine = select(Plan).join(PlanParticipant, PlanParticipant.plan_id == Plan.id).where(PlanParticipant.user_id == uid)
    if past:
        query = (mine.where(Plan.status.in_(CURRENT + ("completed",)), Plan.start_at <= cutoff)
                 .order_by(Plan.start_at.desc()))
    else:
        query = (mine.where(Plan.status.in_(CURRENT), (Plan.start_at.is_(None)) | (Plan.start_at > cutoff))
                 .order_by(Plan.start_at.asc().nulls_last(), Plan.created_at.desc()))
        if not with_stale:
            query = query.where(~_stale_clause())
    with session_scope() as s:
        plans = list(s.scalars(query.limit(limit)))
        stale = set(s.scalars(select(Plan.id).where(Plan.id.in_([p.id for p in plans]), _stale_clause()))) if plans and not past else set()
        out = []
        for plan in plans:
            parts = list(s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id)
                                   .order_by(PlanParticipant.created_at)))
            names = {u.id: u.display_name for u in s.scalars(select(User).where(User.id.in_([p.user_id for p in parts if p.user_id])))}
            me = next((p for p in parts if p.user_id == uid), None)
            booking = s.scalar(select(Booking).where(Booking.plan_id == plan.id, Booking.status == "confirmed"))
            group = s.get(Group, plan.group_id) if plan.group_id else None
            place = plan_place(s, plan, booking)
            option = place["option"]
            plan_chat = s.scalar(select(Conversation.id).where(Conversation.plan_id == plan.id))
            out.append({
                "id": str(plan.id), "title": plan.title, "status": plan.status,
                "venue_name": option.name if option else None, "booked": booking is not None,
                "venue_place_id": _place_id(option) if option else None,
                "confirmation_number": booking.confirmation_number if booking else None,
                "start_at": _iso(plan.start_at), "timezone": plan.timezone,
                "accepted": sum(p.response_status == "accepted" for p in parts), "people": len(parts),
                "my_rsvp": me.response_status if me else None,
                # for the Plans tab (QA §5c): who invited you, who's in it, whether you've voted
                "is_organizer": plan.organizer_id == uid,
                "organizer_name": names.get(plan.organizer_id),
                "people_names": [names[p.user_id] for p in parts if p.user_id in names],
                "party_size": plan.party_size,
                "i_voted": bool(me and s.scalar(select(PlanVote.option_id).where(PlanVote.plan_id == plan.id, PlanVote.participant_id == me.id))),
                "created_at": _iso(plan.created_at),
                "group_id": str(plan.group_id) if plan.group_id else None, "group_name": group.name if group else None,
                "plan_chat_id": str(plan_chat) if plan_chat else None,     # the plan's own shared chat (2+ people)
                "is_past": is_past(plan),
                # one name and one place for every screen (2026-11-02): a place being voted on is a guess, so it is
                # never the plan's name; the place is the booked one, else the vote leader, else none yet
                "name": plan_name(plan, group, [names[p.user_id] for p in parts if p.user_id in names and p.user_id != uid
                                                and p.response_status != "declined"]),
                "place_status": place["status"], "top_votes": place["votes"], "options_count": place["count"],
                "outing": _outing(plan.subcategory),
                # the Plans tab (decided 2026-11-02): an invitation until you open the plan, then a draft until it's
                # decided: the table is booked, or an event was picked and the plan has a time
                "seen": bool(me and (me.is_organizer or me.seen_at is not None)),
                "stale": plan.id in stale,
                "decided": booking is not None or (plan.start_at is not None and s.scalar(select(PlanOption.id).where(
                    PlanOption.plan_id == plan.id, PlanOption.source == "events").limit(1)) is not None),
            })
        return out
