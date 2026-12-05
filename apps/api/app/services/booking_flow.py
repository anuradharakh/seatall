"""Checking tables and booking through the demo provider, tied to the plan tables.

The agent tools are thin wrappers over these functions. The guardrails
(AGENT_DESIGN.md §5) live here, in code the model cannot talk around:
  - a booking names a `plan_options.id` of THIS chat's plan, never a venue the model typed;
  - only the plan's organizer books;
  - the user's explicit OK (`confirmed`) and the cancellation policy are required;
  - one active booking per option, and provider calls carry idempotency keys.
`user_id` and `thread_id` come from the request config, never from the model.
"""

import logging
import re
import uuid
from datetime import date as _date
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.agents import decisions, plan_status
from app.db.models import Booking, Plan, PlanOption, User
from app.db.session import session_scope
from app.persistence.messages import _uuid, save_message
from app.persistence import plan_chat
from app.persistence.plans import current_plan
from app.services import booking_provider as provider
from app.services import booking_sync, clock
from app.services.time_text import to_clock

log = logging.getLogger(__name__)

MATCH_MINUTES = 15  # a requested time within this of a provider slot counts as that slot
E164 = re.compile(r"^\+[1-9][0-9]{6,14}$")


def _fail(reason: str, message: str, **extra) -> dict:
    return {"booked": False, "reason": reason, "message": message, **extra}


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def normalize_phone(raw: str | None) -> str | None:
    """'312-555-0101' / '(312) 555 0101' / '+1 312 555 0101' -> '+13125550101', else None."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+"):
        candidate = "+" + digits
    elif len(digits) == 10:
        candidate = "+1" + digits
    elif len(digits) == 11 and digits.startswith("1"):
        candidate = "+" + digits
    else:
        return None
    return candidate if E164.match(candidate) else None


def _plan_and_option(session, thread_id: str, option_id: str, plan_id: str | None = None):
    plan = current_plan(session, thread_id, plan_id)
    if plan is None:
        return None, None, _fail("no_plan", "There is no plan in this chat yet — rank some venues first.")
    oid = _uuid(option_id)
    option = session.get(PlanOption, oid) if oid else None
    if option is None or option.plan_id != plan.id:
        return plan, None, _fail("unknown_option", "That option is not part of this plan: use an option_id from the plan block.")
    # Tables exist only at places to eat or drink (venue_scout.takes_tables, the scout's own rule): the demo booking
    # service accepts any place, so a bowling alley that became an option got dinner seatings and could be booked.
    from app.services.venue_scout import takes_tables
    if option.source == "events":
        link = (option.snapshot or {}).get("link")
        return plan, None, _fail("event_not_bookable", f"{option.name} is an event: there is nothing to book here. They get tickets or sign up "
                                                      f"on the event's own page{f' ({link})' if link else ''}.")
    if not takes_tables(option.snapshot or {}):
        return plan, None, _fail("not_a_restaurant", f"{option.name} isn't a restaurant or bar, so there is no table to "
                                                     "check or book; they book on the venue's own site.")
    return plan, option, None


def _local_times(slots: list[dict], tz: ZoneInfo) -> list[tuple[str, dict]]:
    out = []
    for slot in slots:
        starts = datetime.fromisoformat(slot["starts_at"].replace("Z", "+00:00")).astimezone(tz)
        out.append((starts.strftime("%H:%M"), slot))
    return out


def _find_slot(slots: list[tuple[str, dict]], want: str | None):
    if not want:
        return None
    best = min(slots, key=lambda ts: abs(_minutes(ts[0]) - _minutes(want)), default=None)
    return best[1] if best and abs(_minutes(best[0]) - _minutes(want)) <= MATCH_MINUTES else None


def _nearest_first(times: list[str], want: str) -> list[str]:
    """The open times closest to the one asked first ("make it 10pm" -> 21:30, 20:00, ...): in clock order the reply
    listed every seating from 17:00 on and the obvious pick was left to the reader."""
    return sorted(times, key=lambda t: (abs(_minutes(t) - _minutes(want)), t))


def _open_slots(place: dict, date: str, party_size: int):
    """Register the venue and list its open slots: (venue, [(local HH:MM, slot)])."""
    venue = provider.register_venue(place)
    if not venue["min_party_size"] <= party_size <= venue["max_party_size"]:
        return venue, None
    avail = provider.availability(venue["venue_id"], date, party_size)
    return venue, _local_times(avail["slots"], ZoneInfo(venue["timezone"]))


def check_table(thread_id: str, option_id: str, date: str | None, time_of_day: str | None,
                party_size: int | None, plan_id: str | None = None) -> dict:
    """Does this option have a table? status: available | no_table_at_time | no_tables_that_day | party_over_max |
    needs_time | timeout | error (with `alternatives` / `max_party` where useful). The provider can't tell a full day
    from a closed one, and "no table at 7" is also what a time with no seating gives, so the names say only that."""
    with session_scope() as s:
        plan, option, err = _plan_and_option(s, thread_id, option_id, plan_id)
        if err:
            return {"status": "not_a_restaurant" if err["reason"] == "not_a_restaurant" else "error",
                    "message": err["message"]}
        place = {**option.snapshot, "place_id": option.external_id, "name": option.name}
        party_size = party_size or plan.party_size
    try:
        date = _date.fromisoformat(date).isoformat() if date else None
    except ValueError:
        date = None
    if not date or not party_size:
        return {"status": "error", "message": "I need a date (YYYY-MM-DD) and a party size to check a table."}

    try:
        venue, slots = _open_slots(place, date, party_size)
    except provider.ProviderUnavailable:
        return {"status": "timeout", "venue_name": place["name"], "message": "The booking system didn't respond."}
    except provider.ProviderError as exc:
        return {"status": "error", "venue_name": place["name"], "message": exc.message}

    base = {"venue_name": venue["name"], "option_id": option_id, "date": date, "party_size": party_size,
            "cancellation_policy": venue.get("cancellation_policy")}
    if slots is None:
        return {**base, "status": "party_over_max", "max_party": venue["max_party_size"],
                "message": f"{venue['name']} seats parties of {venue['min_party_size']}–{venue['max_party_size']}."}
    times = [t for t, _ in slots]
    if not times:
        return {**base, "status": "no_tables_that_day", "alternatives": [],
                "message": f"No open tables at {venue['name']} on {date}."}
    want = to_clock(time_of_day)
    if want is None:
        return {**base, "status": "needs_time", "alternatives": times,
                "message": f"Open times at {venue['name']} on {date}: {', '.join(times)}. Ask which one."}
    slot = _find_slot(slots, want)
    if slot is not None:
        local = next(t for t, sl in slots if sl is slot)          # the seating that exists, not the time asked
        return {**base, "status": "available", "time": local, "asked": want,
                "message": f"{venue['name']} has a table at {local}" + (f" (asked {want})." if local != want else ".")}
    near = _nearest_first(times, want)
    return {**base, "status": "no_table_at_time", "alternatives": near,
            "message": f"{venue['name']} has no table at {want}; open times, closest first: {', '.join(near)}."}


RECHECK = 5          # the plan's top options checked again when its time moves


def recheck_options(plan_id: str, at: datetime | None = None) -> list[dict] | None:
    """Does each of the plan's top options (restaurants and bars) have a table at the plan's time, or at `at` (a move
    still waiting for the organizer's go-ahead)? None when there is nothing to check (no time, no options, already
    booked). Found reviewing batch 3: a place the group agreed on was only re-checked when the organizer booked, so "no
    tables on Sunday" came as a refused booking; and a move was checked only once done, so "make it 10pm" was agreed
    before anyone learned the place has no table at 10."""
    from app.services.venue_scout import takes_tables
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        start = at or (plan.start_at if plan is not None else None)
        if plan is None or start is None or s.scalar(select(Booking.id).where(
                Booking.plan_id == plan.id, Booking.status.in_(("held", "confirmed")))) is not None:
            return None
        local = start.astimezone(ZoneInfo(plan.timezone or "America/Chicago"))
        options = [(str(o.id), o.name) for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id)
                                                          .order_by(PlanOption.rank).limit(RECHECK))
                   if takes_tables(o.snapshot or {})]
        thread = plan.thread_id
        from app.db.models import PlanParticipant
        party = plan.party_size or s.scalar(select(func.count()).select_from(PlanParticipant).where(
            PlanParticipant.plan_id == plan.id, PlanParticipant.response_status != "declined"))
    if not options or not party:
        return None
    out = []
    for option_id, name in options:
        r = check_table(thread, option_id, local.date().isoformat(), local.strftime("%H:%M"), party, plan_id)
        out.append({"name": name, "option_id": option_id, "status": r.get("status"),
                    **({"time": r["time"]} if r.get("time") else {}),
                    **({"alternatives": r["alternatives"]} if r.get("alternatives") else {})})
    return out


def _booking_summary(venue_name: str, local_time: str, date: str, party_size: int, code: str,
                     policy: dict | None, tz_label: str) -> dict:
    return {
        "booked": True, "venue_name": venue_name, "date": date, "time": local_time, "timezone": tz_label,
        "party_size": party_size, "confirmation_code": code, "cancellation_policy": policy,
        "message": f"Booked {venue_name} on {date} at {local_time} {tz_label} for {party_size}. Confirmation {code}.",
    }


def _group_warnings(plan_pk, option_id: str) -> list[dict]:
    """Pending RSVPs: told to the organizer in the summary, never a refusal (the vote rule refuses before this)."""
    with session_scope() as s:
        return plan_status.booking_warnings(plan_status.facts(s, s.get(Plan, plan_pk)), option_id)


def book(thread_id: str, user_id: str, option_id: str, date: str | None, time_of_day: str | None,
         party_size: int | None, confirmed: bool, accept_cancellation_policy: bool,
         phone: str | None, venue_tz: str, plan_id: str | None = None, gate=None) -> dict:
    """Hold, confirm and record a reservation for one plan option (organizer only).

    `gate(plan_pk, summary, params)` is the agent's confirmation check (persistence/confirmations.py). When
    given it replaces the `confirmed` flag: it is called once everything is validated, right before anything
    touches the provider, and returns None only if this exact booking was just confirmed by the person."""
    caller = _uuid(user_id)
    with session_scope() as s:                            # a venue may have cancelled since: look before refusing
        known = current_plan(s, thread_id, plan_id)
        known_id = str(known.id) if known else None
    booking_sync.reconcile_plan(known_id, force=True)   # booking is rare and matters: never trust a stale read
    with session_scope() as s:
        plan, option, err = _plan_and_option(s, thread_id, option_id, plan_id)
        if err:
            return err
        user = s.get(User, caller) if caller else None
        if user is None or plan.organizer_id != caller:
            return _fail("not_organizer", "Only the plan's organizer can book.")
        if plan.status == "booked":
            return _fail("plan_already_booked", "This plan is already booked. Cancel that booking first to book again.")
        from app.persistence import votes
        refused = plan_status.vote_refusal(votes.summary(s, plan), str(option.id))
        if refused:                                       # the vote rule, here so the button and the chat share it
            return _fail(refused["reason"], refused["message"], **{k: v for k, v in refused.items()
                                                                     if k not in ("reason", "message")})
        if gate is None and not confirmed:
            return _fail("not_confirmed", "Not booked: the organizer confirms this exact venue, date, time and party size first.")
        attempt = s.scalar(select(func.count()).select_from(Booking).where(
            Booking.plan_id == plan.id, Booking.option_id == option.id))
        place = {**option.snapshot, "place_id": option.external_id, "name": option.name}
        plan_pk, opt_id = plan.id, option.id
        party_size = party_size or plan.party_size
        guest = {"name": user.full_name or user.display_name, "email": user.email}
        phone_e164 = normalize_phone(phone) or user.phone_e164

    missing = [name for name, value in (("date", date), ("party_size", party_size), ("phone", phone_e164)) if not value]
    if missing:
        return _fail("missing_required_slots", f"Can't book yet — still need: {', '.join(missing)}.", missing=missing)
    try:
        day = _date.fromisoformat(date)
    except ValueError:
        return _fail("bad_date_format", "Date must be YYYY-MM-DD.")
    if day < clock.today_in(venue_tz):
        return _fail("date_in_past", f"{date} is already past in {clock.abbrev(venue_tz)} — pick an upcoming date.")
    want = to_clock(time_of_day)
    if want is None:
        return _fail("missing_required_slots", "Can't book yet — still need: time_of_day.", missing=["time_of_day"])

    try:
        venue, slots = _open_slots(place, date, party_size)
        if slots is None:
            return _fail("party_over_max", f"{venue['name']} seats up to {venue['max_party_size']}.", max_party=venue["max_party_size"])
        if not slots:                       # nothing open that day: other times won't help (was no_table_at_time, no times)
            return _fail("no_tables_that_day", f"{venue['name']} has no open tables on {date}.", alternatives=[])
        slot = _find_slot(slots, want)
        if slot is None:
            return _fail("no_table_at_time", f"{venue['name']} has no table at {want}.",
                         alternatives=_nearest_first([t for t, _ in slots], want))
        policy = venue.get("cancellation_policy")
        if gate is not None:
            local = next(t for t, sl in slots if sl is slot)
            fee = (f"A ${policy['fee_cents'] / 100:.0f} fee applies if cancelled within {policy['free_cancellation_hours']} hours."
                   if policy else "Free to cancel.")
            summary = (f"Book {venue['name']} on {clock.day_text(_date.fromisoformat(date))} at {clock.clock_text(datetime.strptime(local, '%H:%M'))} "
                       f"{clock.abbrev(venue['timezone'], datetime.fromisoformat(f'{date}T{local}').replace(tzinfo=ZoneInfo(venue['timezone'])))}"
                       f" for {party_size}. {fee}")   # the booking's own zone name: CST after the clocks go back, not today's
            warnings = _group_warnings(plan_pk, str(opt_id))
            if warnings:
                summary += " Heads up: " + " ".join(w["text"] for w in warnings)
            # The warnings are part of what is confirmed: if they change before the yes, the gate starts over
            # with the new summary instead of booking on a stale one, unless they only went away (people answered
            # in between: the yes was to something worse, confirmations._only_better).
            blocked = gate(plan_pk, summary, {"option": str(opt_id), "date": date, "time": local, "party_size": party_size,
                                              "phone": phone_e164, "warnings": [w["key"] for w in warnings]})
            decisions.log_decision("booking_guard", plan_id=str(plan_pk), conversation_id=thread_id, user_id=user_id,
                                   input_summary=summary, output={"warnings": [w["key"] for w in warnings]},
                                   route="needs_confirmation" if blocked is not None else "book")
            if blocked is not None:
                # the policy as data too, for the booking sheet's timeline (UX v2 / V9); the summary already says it
                return {"booked": False, "reason": "needs_confirmation", "warnings": [w["code"] for w in warnings],
                        "cancellation_policy": policy, **blocked}
            accept_cancellation_policy = True        # the confirmed summary named the fee
        if policy and not accept_cancellation_policy:
            return _fail("cancellation_policy_not_accepted",
                         f"{venue['name']} charges ${policy['fee_cents'] / 100:.0f} for a cancellation within "
                         f"{policy['free_cancellation_hours']} hours of the reservation; booking needs that "
                         "accepted first.",
                         cancellation_policy=policy)

        key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"seatall:{plan_pk}:{opt_id}:{slot['slot_id']}:{attempt}"))
        hold = provider.create_hold(slot["slot_id"], user_id, party_size, f"{key}:hold")
        try:
            res = provider.confirm_reservation(
                hold["hold_token"], user_id, {**guest, "phone": phone_e164}, f"{key}:confirm",
                accept_cancellation_policy=bool(policy and accept_cancellation_policy))
        except Exception:
            try:
                provider.release_hold(hold["hold_id"])
            except Exception:
                log.warning("could not release hold %s", hold["hold_id"])
            raise
    except provider.ProviderUnavailable:
        return _fail("timeout", "The booking system didn't respond. Nothing was booked; offer to try again.")
    except provider.ProviderError as exc:
        return _fail(exc.code, exc.message)

    starts = datetime.fromisoformat(res["starts_at"].replace("Z", "+00:00"))
    try:
        with session_scope() as s:
            s.add(Booking(
                plan_id=plan_pk, option_id=opt_id, booked_by=caller, provider="mock", status="confirmed",
                start_at=starts, party_size=party_size, booking_phone_e164=phone_e164,
                hold_expires_at=datetime.fromisoformat(hold["expires_at"].replace("Z", "+00:00")),
                confirmation_number=res["confirmation_code"], deposit_cents=None,
                end_at=datetime.fromisoformat(res["ends_at"].replace("Z", "+00:00")),
                confirmed_at=datetime.fromisoformat(res["created_at"].replace("Z", "+00:00")),
                provider_slot_id=res["slot_id"], provider_status="confirmed", last_synced_at=datetime.now(timezone.utc),
                special_requests=res.get("special_requests"),
                **({"cancellation_policy": {**res["cancellation_policy"], "free_cancellation_until": res["free_cancellation_until"]}}
                   if res.get("cancellation_policy") else {}),   # no policy = SQL NULL, not JSON null
                provider_venue_id=venue["venue_id"], provider_hold_id=hold["hold_id"],
                external_ref=res["reservation_id"], idempotency_key=key,
            ))
            plan = s.get(Plan, plan_pk)
            plan.status, plan.selected_option_id, plan.version = "booked", opt_id, plan.version + 1
            option = s.get(PlanOption, opt_id)
            if (option.snapshot or {}).get("venue_cancelled_at"):      # booked there again: no longer "cancelled"
                option.snapshot = {k: v for k, v in option.snapshot.items() if k != "venue_cancelled_at"}
            plan.start_at, plan.end_at = starts, datetime.fromisoformat(res["ends_at"].replace("Z", "+00:00"))
            plan.party_size, plan.timezone = party_size, venue["timezone"]
            booker = s.get(User, caller)
            if booker.phone_e164 is None:      # remembered for the next booking (Beste had to give it every time);
                booker.phone_e164 = phone_e164  # a saved number is never overwritten by one given for a single booking
            who = user.display_name
            line = (f"{who} booked {venue['name']} for {party_size} on {clock.day_text(starts.astimezone(ZoneInfo(venue['timezone'])))} at {clock.clock_text(starts.astimezone(ZoneInfo(venue['timezone'])))}"
                    f" (demo booking, code {res['confirmation_code']}).")
            plan_chat.notify(s, plan, "booking_confirmed", line, actor=caller)
            thread_id = plan.thread_id
    except IntegrityError:
        return _fail("already_booked", "This venue is already booked for this plan.")
    if thread_id:
        save_message(thread_id, user_id, line, sender_type="system", plan_id=str(plan_pk))

    local = starts.astimezone(ZoneInfo(venue["timezone"])).strftime("%H:%M")
    return _booking_summary(venue["name"], local, date, party_size, res["confirmation_code"],
                            res.get("cancellation_policy"), clock.abbrev(venue["timezone"], starts))


def cancel_booking(plan_id: str, user_id: str, confirmed: bool) -> dict:
    """Cancel the plan's active booking (organizer only).

    Without `confirmed` it only previews: the cancellation policy and the fee that
    would apply right now. With it, the booking is cancelled at the provider and the plan goes back to planning with
    its options and votes kept (as when the venue cancels: booking_sync), with a system message in the chat. Ending
    the whole plan is cancel_plan's job; cancelling only the booking used to end it too, losing votes and RSVPs.
    """
    from app.db.models import Plan
    caller, pid = _uuid(user_id), _uuid(plan_id)
    booking_sync.reconcile_plan(plan_id, force=True)      # it may already have been cancelled at the venue
    with session_scope() as s:
        plan = s.get(Plan, pid) if pid else None
        if plan is None:
            return _fail("no_plan", "There is no plan to cancel.")
        if caller is None or plan.organizer_id != caller:
            return _fail("not_organizer", "Only the plan's organizer can cancel the booking.")
        booking = s.scalar(select(Booking).where(
            Booking.plan_id == plan.id, Booking.status.in_(("held", "confirmed"))))
        if booking is None:
            return _fail("no_booking", "This plan has no active booking to cancel.")
        reservation_id, thread_id = booking.external_ref, plan.thread_id
        venue_name = s.get(PlanOption, booking.option_id).name

    try:
        res = provider.get_reservation(reservation_id)
        until = res.get("free_cancellation_until")
        policy = res.get("cancellation_policy")
        late = bool(policy and until and datetime.now(ZoneInfo("UTC")) >= datetime.fromisoformat(until.replace("Z", "+00:00")))
        fee_cents = policy["fee_cents"] if late else 0
        if not confirmed:
            return {"cancelled": False, "needs_confirmation": True, "venue_name": venue_name,
                    "cancellation_policy": policy, "free_cancellation_until": until, "fee_cents": fee_cents,
                    "message": (f"Cancelling {venue_name} costs ${fee_cents / 100:.0f}." if fee_cents
                                else f"Cancelling {venue_name} is free.")}
        res = provider.cancel_reservation(reservation_id)
    except provider.ProviderUnavailable:
        return _fail("timeout", "The booking system didn't respond. Nothing was cancelled; offer to try again.")
    except provider.ProviderError as exc:
        return _fail(exc.code, exc.message)

    fee_cents = res.get("cancellation_fee_charged_cents", 0)
    with session_scope() as s:
        booking = s.scalar(select(Booking).where(Booking.external_ref == reservation_id))
        booking.status, booking.cancelled_reason = "cancelled", "by_user"
        booking.provider_status, booking.last_synced_at = "cancelled", datetime.now(timezone.utc)
        booking.cancellation_fee_cents = fee_cents
        booking.cancelled_at = datetime.fromisoformat(res["cancelled_at"].replace("Z", "+00:00")) if res.get("cancelled_at") else datetime.now(timezone.utc)
        plan = s.get(Plan, booking.plan_id)
        plan.status, plan.selected_option_id, plan.version = "planning", None, plan.version + 1
        plan_chat.notify(s, plan, "booking_cancelled", f"The booking at {venue_name} was cancelled.", actor=caller)
    fee_text = f" A ${fee_cents / 100:.0f} late-cancellation fee applies." if fee_cents else ""
    text = f"The booking at {venue_name} was cancelled.{fee_text}"
    if thread_id:
        save_message(thread_id, user_id, text, sender_type="system", plan_id=plan_id)
    return {"cancelled": True, "venue_name": venue_name, "fee_cents": fee_cents, "message": text}
