"""Past plans leave Home: a plan whose time has gone by (4 hours after it started) is listed under the Profile's past
plans and is read-only in the app. Found on Beste's Home: a booked plan from Oct 15 with a Cancel button that couldn't
work. No LLM.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Plan
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid

BESTE, ANU = str(sid("user", "beste")), str(sid("user", "anu"))


def make_plan(chat, hours_from_now, status="planning"):
    record_participants(chat, BESTE, None, [BESTE, ANU])
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        plan.start_at = None if hours_from_now is None else datetime.now(timezone.utc) + timedelta(hours=hours_from_now)
        plan.status = status
        return str(plan.id)


def test_home_lists_what_is_coming_and_the_profile_what_has_passed(seeded):
    client = TestClient(__import__("main").app)
    soon, tonight, untimed = make_plan("past-1", 24), make_plan("past-2", -2), make_plan("past-3", None)
    gone, done = make_plan("past-4", -24 * 10, "booked"), make_plan("past-5", -24 * 3, "completed")
    cancelled = make_plan("past-6", -24 * 2, "cancelled")

    home = [p["id"] for p in client.get("/api/me/plans", params={"user_id": BESTE}).json()["plans"]]
    past = client.get("/api/me/plans", params={"user_id": BESTE, "past": "true"}).json()["plans"]
    assert {soon, tonight, untimed} <= set(home) and not {gone, done} & set(home)   # 2 h in: still on Home
    assert [p["id"] for p in past if p["id"] in (gone, done)] == [done, gone]        # most recent first
    assert all(p["is_past"] for p in past) and cancelled not in [p["id"] for p in past]

    view = client.get(f"/api/plans/{gone}", params={"user_id": BESTE}).json()
    assert view["is_past"] is True
    assert client.get(f"/api/plans/{soon}", params={"user_id": BESTE}).json()["is_past"] is False
