"""Rules decided with the RSVP screens (2026-10-28, docs/QA_TEST_PLAN.md §5b): a time move asks everyone again,
including people who declined (R-09), and on a booked plan the organizer's alert says when the table no longer
matches who can still come (R-11)."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.db.models import Notification, PlanParticipant
from app.db.session import session_scope
from app.persistence import plan_edits, rsvp
from app.persistence.plans import record_participants
from scripts.seed import sid
from tests.db.test_booking_sync import ALBERTO, BESTE, new_booking

ANU = str(sid("user", "anu"))


@pytest.fixture(scope="module", autouse=True)
def database_and_provider(seeded, provider):
    """The migrated, seeded database and the running booking service."""


def answer_of(plan_id, user_id):
    with session_scope() as s:
        return s.scalar(select(PlanParticipant.response_status).where(
            PlanParticipant.plan_id == plan_id, PlanParticipant.user_id == user_id))


def organizer_alerts(plan_id):
    with session_scope() as s:
        return [n.body for n in s.scalars(select(Notification).where(
            Notification.plan_id == plan_id, Notification.type == "rsvp_changed", Notification.user_id == ALBERTO))]


def test_a_time_move_asks_again_even_those_who_could_not_make_the_old_time():
    chat = "rules-move"
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE, ANU])
    from app.db.models import Plan
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.start_at = datetime.now().astimezone() + timedelta(days=4)
        plan_id = str(plan.id)
    rsvp.set_rsvp(plan_id, BESTE, "declined")
    rsvp.set_rsvp(plan_id, ANU, "accepted")
    plan_edits.reschedule(plan_id, ALBERTO, (datetime.now().astimezone() + timedelta(days=5)).isoformat())
    assert answer_of(plan_id, BESTE) == "pending" and answer_of(plan_id, ANU) == "pending"
    assert answer_of(plan_id, ALBERTO) == "accepted"                     # the organizer chose the new time


def test_the_organizer_is_told_when_the_booked_table_no_longer_matches():
    plan_id, _, _ = new_booking("rules-table")                       # Alberto (organizer) and Beste, table for 2
    rsvp.set_rsvp(plan_id, BESTE, "accepted")
    assert "booked for" not in organizer_alerts(plan_id)[-1]              # 2 coming, table for 2: nothing to say
    rsvp.set_rsvp(plan_id, BESTE, "declined")
    assert organizer_alerts(plan_id)[-1] == (
        "Beste can't make it. The table at Sync Bistro is booked for 2; 1 can still come (1 said it works, 0 haven't answered).")
