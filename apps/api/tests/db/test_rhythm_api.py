"""Rhythm through the API (readiness plan C7, C11): the admin sets it, groups carry it, Home's "noticed" lists the
overdue ones, and a friend's profile reads your nights out together.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Message, Plan, PlanParticipant
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO, BESTE, MINHAE = (str(sid("user", h)) for h in ("alberto", "beste", "minhae"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


def new_group(client, name):
    r = client.post("/api/groups", params={"user_id": BESTE}, json={"name": name, "member_ids": [ALBERTO]})
    assert r.status_code == 200, r.text
    return r.json()


def outing(group_id, days_ago, people=(BESTE, ALBERTO), status="completed"):
    with session_scope() as s:
        plan = Plan(organizer_id=uuid.UUID(BESTE), group_id=uuid.UUID(group_id), status=status, title=f"Out {days_ago}",
                    start_at=datetime.now(timezone.utc) - timedelta(days=days_ago))
        s.add(plan)
        s.flush()
        s.add_all(PlanParticipant(plan_id=plan.id, user_id=uuid.UUID(p), is_organizer=p == BESTE, response_status="accepted")
                  for p in people)
        return str(plan.id)


def mine(client, gid, user=BESTE):
    return next(g for g in client.get("/api/me/groups", params={"user_id": user}).json()["groups"] if g["id"] == gid)


def test_the_admin_sets_the_rhythm_and_the_chat_says_so(client):
    g = new_group(client, "Rhythm Set")
    put = lambda user, **b: client.put(f"/api/groups/{g['id']}/rhythm", params={"user_id": user}, json=b)
    assert put(ALBERTO, frequency="weekly", day="thu").status_code == 403         # members can't
    assert put(BESTE, frequency="yearly").status_code == 422
    assert put(BESTE, frequency="weekly", day="someday").status_code == 422
    r = put(BESTE, frequency="weekly", day="thu", time="19:00")
    assert r.status_code == 200 and r.json()["recurring"] == {"frequency": "weekly", "day": "thu", "time": "19:00"}
    assert r.json()["rhythm"]["label"] == "Thursdays"
    with session_scope() as s:
        last = s.scalar(select(Message.text).where(Message.conversation_id == uuid.UUID(g["conversation_id"])).order_by(Message.id.desc()).limit(1))
    assert last == "Beste set the group's rhythm: Thursdays."
    assert put(BESTE, frequency=None).json()["recurring"] is None


def test_an_overdue_group_is_noticed_until_something_is_planned(client):
    g = new_group(client, "Rhythm Noticed")
    client.put(f"/api/groups/{g['id']}/rhythm", params={"user_id": BESTE}, json={"frequency": "weekly", "day": "thu"})
    outing(g["id"], 20)
    noticed = lambda: [n["group_id"] for n in client.get("/api/me/noticed", params={"user_id": BESTE}).json()["noticed"]]
    assert mine(client, g["id"])["rhythm"]["overdue"] is True and g["id"] in noticed()
    outing(g["id"], -3, status="planning")                                             # a plan for next week
    assert g["id"] not in noticed()


def test_a_rhythm_is_learned_from_past_outings(client):
    g = new_group(client, "Rhythm Learned")
    for d in (70, 42, 14):
        outing(g["id"], d)
    r = mine(client, g["id"])["rhythm"]
    assert (r["source"], r["label"], r["outings"], r["overdue"]) == ("learned", "about monthly", 3, False)


def test_nights_out_together_count_only_the_ones_you_both_went_to(client):
    g = new_group(client, "Rhythm Together")
    both = [outing(g["id"], d) for d in (40, 20)]
    outing(g["id"], 10, people=(BESTE,))                                              # Alberto wasn't there
    t = client.get(f"/api/me/friends/{ALBERTO}/together", params={"user_id": BESTE}).json()
    ids = {o["plan_id"] for o in t["outings"]}
    assert set(both) <= ids and t["nights_out"] >= 2
    assert client.get(f"/api/me/friends/{uuid.uuid4()}/together", params={"user_id": BESTE}).status_code == 404


def test_a_group_usually_does_what_its_past_outings_were(client):
    g = new_group(client, "Rhythm Usually")
    for d, kind in ((40, "bar"), (25, "bar"), (10, "activity_venue")):
        pid = outing(g["id"], d)
        with session_scope() as s:
            s.get(Plan, uuid.UUID(pid)).subcategory = kind
    usual = mine(client, g["id"])["rhythm"]["usually"]
    assert [(u["key"], u["count"]) for u in usual] == [("bar", 2), ("activity_venue", 1)]
