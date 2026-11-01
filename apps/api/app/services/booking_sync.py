"""Keeping SeatAll's booking in step with the provider.

The provider can change a reservation without SeatAll asking: the venue cancels. SeatAll reads the
reservation when a plan is opened or worked on (at most every BOOKING_SYNC_SECONDS) and, if the
provider says it is cancelled, marks the booking and plan, tells the group, and leaves the options in
place so the agent can offer to find another table. See docs/BOOKING_SERVICE_DATA_MODEL.md section 9.
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.db.models import Booking, Plan, PlanOption
from app.db.session import session_scope
from app.persistence import plan_chat
from app.persistence.messages import _uuid
from app.persistence.plan_edits import when_text
from app.services import booking_provider as provider

log = logging.getLogger(__name__)


def sync_seconds() -> int:
    return int(os.getenv("BOOKING_SYNC_SECONDS", "300"))


def demo_tools_enabled() -> bool:
    return os.getenv("SEATALL_DEMO_TOOLS", "false").lower() in ("1", "true", "yes")


def _utc(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def reconcile_plan(plan_id: str | None, force: bool = False) -> dict | None:
    """Ask the provider about the plan's confirmed booking if we have not lately.

    Returns a description when this call found it cancelled (nothing otherwise). Best effort: a provider
    that does not answer leaves everything as it was.
    """
    pid = _uuid(plan_id) if plan_id else None
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        booking = s.scalar(select(Booking).where(
            Booking.plan_id == pid, Booking.status == "confirmed", Booking.external_ref.is_not(None)))
        if booking is None:
            return None
        if not force and booking.last_synced_at and now - booking.last_synced_at < timedelta(seconds=sync_seconds()):
            return None
        reference = booking.external_ref
    try:
        reservation = provider.get_reservation(reference)
        reason = None
        if reservation["status"] == "cancelled":
            cancelled = [e for e in provider.get_events(reference) if e["type"] == "cancelled"]
            reason = ((cancelled[-1].get("data") or {}).get("reason")) if cancelled else None
    except (provider.ProviderUnavailable, provider.ProviderError):
        log.warning("could not reconcile booking %s with the provider", reference)
        return None

    announce = None
    with session_scope() as s:
        booking = s.scalar(select(Booking).where(Booking.external_ref == reference).with_for_update())
        if booking is None or booking.status != "confirmed":
            return None                                    # another request already handled it
        booking.last_synced_at = now
        if reservation["status"] != "cancelled":
            return None
        by_venue = reservation.get("cancelled_by") == "venue"
        booking.status, booking.provider_status = "cancelled", "cancelled"
        booking.cancelled_reason = "by_venue" if by_venue else "by_user"
        booking.cancelled_at = _utc(reservation.get("cancelled_at")) or now
        booking.cancellation_fee_cents = reservation.get("cancellation_fee_charged_cents", 0)
        plan = s.get(Plan, booking.plan_id)
        venue = s.get(PlanOption, booking.option_id).name
        when = when_text(booking.start_at, plan.timezone)
        who = "The venue" if by_venue else "The guest"
        why = f" ({reason})" if reason else ""
        # The plan goes back to planning with its options and votes kept, so the group can pick again.
        plan.status, plan.selected_option_id, plan.version = "planning", None, plan.version + 1
        if by_venue:      # labelled on the place (QA B-02): its votes stay, but nobody mistakes it for a live pick
            option = s.get(PlanOption, booking.option_id)
            option.snapshot = {**(option.snapshot or {}), "venue_cancelled_at": booking.cancelled_at.isoformat()}
        line = (f"{venue} cancelled the reservation for {when}{why}. Nobody was charged. "
                "Ask @SeatAll to find another table or another place.") if by_venue else (
                f"The reservation at {venue} for {when} was cancelled outside SeatAll. "
                "Ask @SeatAll to find another table or another place.")
        plan_chat.notify(s, plan, "booking_cancelled", line)
        announce = (plan_chat.conversation_id(s, plan), str(plan.organizer_id), line, str(plan.id))
        result = {"plan_id": str(plan.id), "venue": venue, "cancelled_by": "venue" if by_venue else "guest",
                  "reason": reason, "message": line}
    plan_chat.announce(*announce)
    return result
