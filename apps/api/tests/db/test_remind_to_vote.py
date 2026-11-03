"""The organizer's "Remind to vote" button: an alert to everyone who hasn't voted, one chat line with counts only,
organizer only, at most once an hour. No LLM.

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues
from app.db.models import Message, Notification, Plan
from app.db.session import session_scope
from app.persistence import votes
from app.persistence.plans import record_participants
from scripts.seed import sid

ALBERTO, BESTE, ANU = (str(sid("user", h)) for h in ("alberto", "beste", "anu"))
VENUES = [{"place_id": "rv-a", "name": "Alpha", "address": "1 A St", "rating": 4.5},
          {"place_id": "rv-b", "name": "Beta", "address": "2 B St", "rating": 4.4}]


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def make_plan(chat):
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE, ANU])
    ranked = rank_venues.func(venues=VENUES, config={"configurable": {"user_id": ALBERTO, "thread_id": chat}})
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))
    return plan_id, [v["option_id"] for v in ranked["ranked_venues"]]


def reminders(plan_id):
    with session_scope() as s:
        return sorted(str(n.user_id) for n in s.scalars(select(Notification).where(
            Notification.plan_id == uuid.UUID(plan_id), Notification.type == "reminder")))


def test_only_people_who_havent_voted_are_reminded_and_the_chat_line_names_nobody(client):
    plan_id, (alpha, _) = make_plan("remind-1")
    votes.cast_vote(plan_id, BESTE, alpha)
    r = client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO})
    assert r.status_code == 200 and r.json() == {"reminded": 1, "voted": 1, "eligible": 3}
    assert reminders(plan_id) == [ANU]                                   # not Beste (voted), not Alberto (asked)
    with session_scope() as s:
        lines = [m.text for m in s.scalars(select(Message).where(Message.plan_id == uuid.UUID(plan_id),
                                                                  Message.sender_type == "system"))]
    line = next(t for t in lines if "reminded" in t)
    assert line == "Alberto reminded everyone who hasn't voted yet (1 of 3 has voted)." and "Anu" not in line


def test_once_an_hour_and_only_the_organizer(client):
    plan_id, _ = make_plan("remind-2")
    assert client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": BESTE}).status_code == 403
    assert client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO}).status_code == 200
    again = client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO})
    assert again.status_code == 409 and "remind them again in" in again.json()["detail"]
    assert len(reminders(plan_id)) == 2                                  # Beste and Anu, once


def test_nobody_to_remind_when_everyone_has_voted(client):
    plan_id, (alpha, beta) = make_plan("remind-3")
    for who in (ALBERTO, BESTE, ANU):
        votes.cast_vote(plan_id, who, alpha)
    r = client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO})
    assert r.status_code == 200 and r.json()["reminded"] == 0 and reminders(plan_id) == []


def test_the_app_is_told_who_a_reminder_would_reach_not_counting_the_organizer(client):
    """The Remind button shows only while `waiting` > 0 (Beste, 2026-11-02): a reminder never goes to the organizer, so
    "everyone but the organizer voted" has nobody to remind, though `all_voted` is still false."""
    plan_id, (alpha, _) = make_plan("remind-4")
    view = lambda: client.get(f"/api/plans/{plan_id}", params={"user_id": ALBERTO}).json()["votes"]
    assert view()["waiting"] == 2                                          # Beste and Anu
    votes.cast_vote(plan_id, BESTE, alpha)
    votes.cast_vote(plan_id, ANU, alpha)
    v = view()
    assert v["waiting"] == 0 and v["all_voted"] is False                   # only the organizer hasn't voted
    r = client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO})
    assert r.json()["reminded"] == 0 and reminders(plan_id) == []         # and nothing is sent


def test_a_new_time_starts_a_new_round_of_reminders(client):
    from datetime import datetime, timedelta, timezone
    from app.persistence import plan_edits
    plan_id, _ = make_plan("remind-5")
    assert client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO}).status_code == 200
    assert client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO}).status_code == 409   # within the hour
    plan_edits.reschedule(plan_id, ALBERTO, datetime.now(timezone.utc) + timedelta(days=4))
    again = client.post(f"/api/plans/{plan_id}/remind-votes", params={"user_id": ALBERTO})
    assert again.status_code == 200 and again.json()["reminded"] == 2                                       # after the move
