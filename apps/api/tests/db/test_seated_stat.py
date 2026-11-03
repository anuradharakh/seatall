"""The landing screen's "N seated this month" (readiness plan C1): people at confirmed bookings this calendar month.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Booking, Plan, PlanOption
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def booking(chat, when, party, status="confirmed"):
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        opt = PlanOption(plan_id=plan.id, source="google_places", external_id=f"seated-{chat}", name="Alpha", rank=1,
                         match_score=90, snapshot={"name": "Alpha"})
        s.add(opt)
        s.flush()
        s.add(Booking(plan_id=plan.id, option_id=opt.id, booked_by=uuid.UUID(ALBERTO), status=status, start_at=when,
                      party_size=party, booking_phone_e164="+13125550101", idempotency_key=f"seated-{chat}"))


def test_it_counts_people_at_confirmed_bookings_this_month_only(client):
    before = client.get("/api/stats/seated").json()
    assert set(before) == {"people", "month"} and before["people"] >= 0               # no names, ever
    now = datetime.now(timezone.utc)
    booking("seated-1", now, 4)                                                         # this month
    booking("seated-2", now, 6, status="cancelled")                                     # cancelled: not seated
    booking("seated-3", now - timedelta(days=62), 5)                                    # an earlier month
    after = client.get("/api/stats/seated").json()
    assert after["people"] - before["people"] == 4
