"""S15c gate: free times people offer, who can see them, and the group-level answer (no LLM needed).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import check_availability, offer_availability, resolve_participants
from app.db.models import AvailabilitySlot, Plan, PlanParticipant
from app.db.session import session_scope
from app.persistence import availability
from scripts.seed import sid

ANU, BESTE, MINHAE, ALBERTO, DIEGO = (str(sid("user", h)) for h in ("anu", "beste", "minhae", "alberto", "diego"))
TEAM = str(sid("group-chat", "seatall_team"))


def day(n, hour, minute=0):
    d = datetime.now(timezone.utc) + timedelta(days=n)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def plan(seeded, client):
    resolve_participants.func(config={"configurable": {"user_id": ANU, "thread_id": TEAM}}, people_text="")
    with session_scope() as s:
        return {"id": str(s.scalar(select(Plan.id).where(Plan.thread_id == TEAM)))}


def put(client, plan, user, slots):
    return client.put(f"/api/plans/{plan['id']}/availability", params={"user_id": user}, json={"slots": slots})


def slot(a, b):
    return {"start_at": a.isoformat(), "end_at": b.isoformat()}


def no_calendar(user_id, time_min, time_max):
    return None


def test_entered_times_replace_the_previous_ones_and_belong_to_one_person(client, plan):
    assert put(client, plan, BESTE, [slot(day(2, 18), day(2, 21)), slot(day(3, 18), day(3, 21))]).json() == {"slots": 2}
    assert put(client, plan, BESTE, [slot(day(4, 12), day(4, 15))]).json() == {"slots": 1}               # a replacement, not an addition
    mine = client.get(f"/api/plans/{plan['id']}/availability", params={"user_id": BESTE}).json()["my_slots"]
    assert len(mine) == 1
    others = client.get(f"/api/plans/{plan['id']}/availability", params={"user_id": ANU}).json()
    assert others["my_slots"] == []                                                                       # Anu never sees Beste's times
    assert mine[0]["start_at"] not in str(others)


def test_rules_for_offering_times(client, plan):
    assert put(client, plan, DIEGO, [slot(day(2, 18), day(2, 20))]).status_code == 403                   # not in the plan
    assert put(client, plan, BESTE, [slot(day(2, 20), day(2, 18))]).status_code == 422                   # ends before it starts
    assert put(client, plan, BESTE, [slot(day(-3, 18), day(-3, 20))]).status_code == 422                 # in the past
    assert put(client, plan, BESTE, [slot(day(60, 18), day(60, 20))]).status_code == 422                 # too far ahead
    assert put(client, plan, BESTE, [slot(day(2, 18), day(2, 19))] * 21).status_code == 422              # too many
    assert put(client, plan, BESTE, [{"start_at": "later", "end_at": "soon"}]).status_code == 422
    assert client.get(f"/api/plans/{plan['id']}/availability", params={"user_id": DIEGO}).status_code == 403
    assert put(client, plan, BESTE, []).json() == {"slots": 0}                                           # clearing is allowed


def test_the_group_answer_uses_the_best_source_per_person(client, plan):
    put(client, plan, BESTE, [slot(day(2, 18), day(2, 21))])
    r = availability.for_plan(TEAM, [ANU, BESTE, MINHAE], "America/Chicago", busy_for=lambda u, a, b: [] if u == ANU else None)
    assert r["sources"]["calendar"] == ["Anu"]                                                           # a calendar (even an empty one) wins
    assert r["sources"]["slots"] == ["Beste"]                                                            # Beste entered times
    assert r["sources"]["preferred_times"] == ["Minhae"] or r["sources"]["none"] == ["Minhae"]           # profile preferences, else nothing
    assert "Alberto" not in str(r["sources"])                                                            # only the people asked about


def test_a_calendar_wins_over_entered_times(client, plan):
    r = availability.for_plan(TEAM, [BESTE], "America/Chicago", busy_for=lambda u, a, b: [])
    assert r["sources"]["calendar"] == ["Beste"] and r["sources"]["slots"] == []


def test_declined_people_are_left_out(client, plan):
    with session_scope() as s:
        s.get(PlanParticipant, s.scalar(select(PlanParticipant.id).where(
            PlanParticipant.plan_id == uuid.UUID(plan["id"]), PlanParticipant.user_id == uuid.UUID(MINHAE)))).response_status = "declined"
    r = availability.for_plan(TEAM, [ANU, BESTE, MINHAE], "America/Chicago", busy_for=no_calendar)
    names = [n for group in r["sources"].values() for n in group]
    assert "Minhae" not in names and {"Anu", "Beste"} <= set(names)
    assert put(client, plan, MINHAE, [slot(day(2, 18), day(2, 20))]).status_code == 403                  # and they can't offer times


def test_the_chat_tools_record_free_times_and_report_sources_without_details(client, plan):
    cfg = lambda u: {"configurable": {"user_id": u, "thread_id": TEAM}}
    d = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
    out = offer_availability.func(date=d, start_time="1pm", end_time="5pm", config=cfg(ALBERTO))
    assert out["saved"] is True and out["slots"] == 1
    assert offer_availability.func(date=d, start_time="5pm", end_time="2pm", config=cfg(ALBERTO))["saved"] is False
    assert offer_availability.func(date=d, start_time="soonish", end_time="5pm", config=cfg(ALBERTO))["saved"] is False
    assert offer_availability.func(date=d, start_time="1pm", end_time="2pm", config={"configurable": {"user_id": ALBERTO, "thread_id": "no-plan"}})["saved"] is False

    avail = check_availability.func(member_ids=[ANU, BESTE, ALBERTO], config=cfg(ANU))
    # how many people each source covers, never who or their times (batch 2: the names said whose data was whose)
    assert avail["people_by_source"]["entered_times"] == 2 and "Alberto" not in str(avail.get("people_by_source"))
    assert set(avail) >= {"proposed_times", "people_by_source", "based_on", "note"}
    assert d not in str(avail["people_by_source"])


def test_free_times_give_counts_per_start_time_to_people_in_the_plan_only(client, plan):
    put(client, plan, BESTE, [slot(day(2, 18), day(2, 21))])
    r = availability.free_times(plan["id"], ANU, days=3, busy_for=lambda u, a, b: [] if u == ANU else None)
    assert r["times"] and all({"start", "label", "free", "of", "fits_usual_times", "of_usual"} <= set(t) for t in r["times"])
    assert all(t["of"] >= 2 for t in r["times"])                                     # Anu's calendar and Beste's times count
    assert "Beste" not in str(r) and "Anu" not in str(r)                             # counts only, never who
    api = client.get(f"/api/plans/{plan['id']}/free-times", params={"user_id": ANU, "days": 2})
    assert api.status_code == 200 and api.json()["times"]
    assert client.get(f"/api/plans/{plan['id']}/free-times", params={"user_id": DIEGO}).status_code == 403   # not in the plan
    assert client.get(f"/api/plans/{uuid.uuid4()}/free-times", params={"user_id": ANU}).status_code == 404
